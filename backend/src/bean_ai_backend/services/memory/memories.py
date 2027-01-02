"""What bean remembers between chats, always scoped to one user."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal
from uuid import UUID

from sqlalchemy import ColumnElement, and_, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.clock import today
from ...models.memories import (
    AgentMemory,
    MemoryEnd,
    MemoryReplacement,
    PersonalMemory,
    TidyMark,
)
from .constants import MAX_MEMORY_LENGTH, MAX_TOTAL_CHARS, SECRET_WORDS
from .history import load_history

# user: a fact about the person. work: something bean learned about doing a task for them.
About = Literal["user", "work"]
TABLES: dict[About, type[PersonalMemory] | type[AgentMemory]] = {
    "user": PersonalMemory,
    "work": AgentMemory,
}


class MemoryNotSaved(Exception):
    """Why a memory was refused. What to tell the model or the user is up to the caller."""


class MemoryEmpty(MemoryNotSaved):
    pass


class MemoryIsSecret(MemoryNotSaved):
    pass


class MemoryTooLong(MemoryNotSaved):
    def __init__(self, length: int) -> None:
        super().__init__(f"{length} of {MAX_MEMORY_LENGTH} characters")
        self.length = length


class MemoryFull(MemoryNotSaved):
    def __init__(self, used: int) -> None:
        super().__init__(f"{used} of {MAX_TOTAL_CHARS} characters used")
        self.used = used


class MemoryEnded(MemoryNotSaved):
    """The day it was true until has already passed."""


@dataclass
class Memories:
    user: list[PersonalMemory]
    work: list[AgentMemory]


@dataclass(frozen=True)
class KnownFact:
    """A fact bean shouldn't bring up again. Declined: not even with another end date."""

    content: str
    ends_on: date | None
    declined: bool


def _active() -> ColumnElement[bool]:
    """Facts that are used: kept, and not past their last day."""
    return and_(
        PersonalMemory.status == "kept",
        or_(PersonalMemory.ends_on.is_(None), PersonalMemory.ends_on >= today()),
    )


async def load(session: AsyncSession, user_id: UUID) -> Memories:
    """Everything bean remembers and uses for this user, oldest first."""
    user = await session.scalars(
        select(PersonalMemory)
        .where(PersonalMemory.user_id == user_id, _active())
        .order_by(PersonalMemory.created_at, PersonalMemory.id)
    )
    work = await session.scalars(
        select(AgentMemory)
        .where(AgentMemory.user_id == user_id)
        .order_by(AgentMemory.created_at, AgentMemory.id)
    )
    return Memories(user=list(user), work=list(work))


async def declined(session: AsyncSession, user_id: UUID) -> list[PersonalMemory]:
    """The facts the user took back, oldest first."""
    return list(
        await session.scalars(
            select(PersonalMemory)
            .where(
                PersonalMemory.user_id == user_id, PersonalMemory.status == "declined"
            )
            .order_by(PersonalMemory.created_at, PersonalMemory.id)
        )
    )


async def expired(session: AsyncSession, user_id: UUID) -> list[PersonalMemory]:
    """Kept facts whose last day has passed, oldest first. Not used, only shown to the user."""
    return list(
        await session.scalars(
            select(PersonalMemory)
            .where(
                PersonalMemory.user_id == user_id,
                PersonalMemory.status == "kept",
                PersonalMemory.ends_on < today(),
            )
            .order_by(PersonalMemory.ends_on, PersonalMemory.id)
        )
    )


async def every_fact(session: AsyncSession, user_id: UUID) -> list[KnownFact]:
    """What bean shouldn't bring up again: the facts it uses, and the declined ones with all their
    earlier wordings. Expired facts aren't here, because they can become true again."""
    history = await load_history(session, user_id)
    used = (await load(session, user_id)).user
    taken_back = await declined(session, user_id)
    earlier = [e.fact for fact in taken_back for e in history.before(fact.id)]
    return [
        *(KnownFact(f.content, f.ends_on, declined=False) for f in used),
        *(KnownFact(f.content, None, declined=True) for f in [*taken_back, *earlier]),
    ]


def clean(content: str) -> str:
    """The text as it is stored. Raises MemoryNotSaved if it breaks the rules for a memory."""
    # One line, so a memory can't pretend to be a new section of the prompt.
    content = " ".join(content.split())
    if not content:
        raise MemoryEmpty
    if len(content) > MAX_MEMORY_LENGTH:
        raise MemoryTooLong(len(content))
    if SECRET_WORDS.search(content):
        raise MemoryIsSecret
    return content


async def _used_chars(session: AsyncSession, user_id: UUID, about: About) -> int:
    table = TABLES[about]
    mine = table.user_id == user_id
    if about == "user":
        mine = and_(mine, _active())
    used = await session.scalar(
        select(func.coalesce(func.sum(func.char_length(table.content)), 0)).where(mine)
    )
    return used or 0


async def write(
    session: AsyncSession,
    user_id: UUID,
    about: About,
    content: str,
    ends_on: date | None = None,
) -> UUID | None:
    """Save one memory; saving the same one twice keeps one. Raises MemoryNotSaved.

    `ends_on` is the last day a fact about the user is true. Facts about the work have none.
    Returns the id of a new or changed fact about the user, to show it under the reply.
    """
    content = clean(content)
    if ends_on and ends_on < today():
        raise MemoryEnded
    used = await _used_chars(session, user_id, about)
    if used + len(content) > MAX_TOTAL_CHARS:
        raise MemoryFull(used)
    if about == "user":
        return await _write_fact(session, user_id, content, ends_on)
    await session.execute(
        insert(AgentMemory)
        .values(user_id=user_id, content=content)
        .on_conflict_do_nothing(index_elements=["user_id", "content"])
    )
    return None


async def _write_fact(
    session: AsyncSession, user_id: UUID, content: str, ends_on: date | None
) -> UUID | None:
    fact = await session.scalar(
        select(PersonalMemory)
        .where(
            PersonalMemory.user_id == user_id,
            PersonalMemory.content == content,
            PersonalMemory.status != "replaced",
        )
        .with_for_update(of=PersonalMemory)
    )
    if fact is None:
        id = await session.scalar(
            insert(PersonalMemory)
            .values(user_id=user_id, content=content)
            # Another request saved the same fact just now.
            .on_conflict_do_nothing()
            .returning(PersonalMemory.id)
        )
    elif fact.status == "kept" and fact.ends_on == ends_on:
        return None
    else:
        # Declined or expired before, or it ends on another day now.
        id = fact.id
        await session.execute(
            update(PersonalMemory)
            .where(PersonalMemory.id == id)
            .values(status="kept", created_at=func.now())
        )
        await session.execute(delete(MemoryEnd).where(MemoryEnd.memory_id == id))
        await session.execute(delete(TidyMark).where(TidyMark.memory_id == id))
    if id and ends_on:
        await session.execute(insert(MemoryEnd).values(memory_id=id, ends_on=ends_on))
    return id


async def show_on(
    session: AsyncSession, user_id: UUID, ids: Sequence[UUID], message_id: UUID
) -> list[PersonalMemory]:
    """Show these facts under the reply; returns the ones that are still there."""
    if not ids:
        return []
    mine = and_(PersonalMemory.id.in_(ids), PersonalMemory.user_id == user_id)
    await session.execute(
        update(PersonalMemory).where(mine).values(message_id=message_id)
    )
    return list(await session.scalars(select(PersonalMemory).where(mine)))


async def decline(session: AsyncSession, user_id: UUID, memory_id: UUID) -> bool:
    """Stop using a fact, and don't learn it again; False if the user has none with this id."""
    declined = await session.scalar(
        update(PersonalMemory)
        .where(
            PersonalMemory.id == memory_id,
            PersonalMemory.user_id == user_id,
            PersonalMemory.status != "replaced",
        )
        .values(status="declined")
        .returning(PersonalMemory.id)
    )
    return declined is not None


async def forget(session: AsyncSession, user_id: UUID, memory_id: UUID) -> bool:
    """Delete the user's memory and all its earlier wordings; False if they have none with this id."""
    fact = await _lock_current(session, user_id, memory_id)
    if fact is not None:
        history = await load_history(session, user_id)
        ids = [fact.id, *(e.fact.id for e in history.before(fact.id))]
        await session.execute(
            delete(PersonalMemory).where(
                PersonalMemory.id.in_(ids), PersonalMemory.user_id == user_id
            )
        )
        return True
    deleted = await session.scalar(
        delete(AgentMemory)
        .where(AgentMemory.id == memory_id, AgentMemory.user_id == user_id)
        .returning(AgentMemory.id)
    )
    return deleted is not None


async def undo(session: AsyncSession, user_id: UUID, memory_id: UUID) -> bool:
    """Take back the last merge: delete this fact and use the ones it replaced again.

    False if the user has no such merged fact in use. Raises MemoryFull if the old ones don't fit;
    roll back then.
    """
    merged = await _lock_current(session, user_id, memory_id)
    if merged is None or merged.status != "kept":
        return False
    back = [
        e.fact for e in (await load_history(session, user_id)).last_change(merged.id)
    ]
    if not back:
        return False
    # The links go with it, so nothing below still counts as replaced by it.
    await session.execute(delete(PersonalMemory).where(PersonalMemory.id == merged.id))
    for fact in back:
        # The user may have said the same thing again since. Then that one stays.
        twin_id = await session.scalar(
            select(PersonalMemory.id).where(
                PersonalMemory.user_id == user_id,
                PersonalMemory.content == fact.content,
                PersonalMemory.status != "replaced",
            )
        )
        if twin_id is not None:
            await session.execute(
                update(MemoryReplacement)
                .where(MemoryReplacement.new_id == fact.id)
                .values(new_id=twin_id)
            )
            await session.execute(
                delete(PersonalMemory).where(PersonalMemory.id == fact.id)
            )
        id = twin_id or fact.id
        await session.execute(
            update(PersonalMemory).where(PersonalMemory.id == id).values(status="kept")
        )
        # Or the next night would merge them again.
        await session.execute(
            insert(TidyMark)
            .values(memory_id=id, mark="left_alone")
            .on_conflict_do_update(
                index_elements=["memory_id"], set_={"mark": "left_alone"}
            )
        )
    used = await _used_chars(session, user_id, "user")
    if used > MAX_TOTAL_CHARS:
        raise MemoryFull(used)
    return True


async def _lock_current(
    session: AsyncSession, user_id: UUID, memory_id: UUID
) -> PersonalMemory | None:
    """The user's fact with this id, held until the transaction ends. Not an earlier wording: those
    are only reached through the fact that replaced them."""
    return await session.scalar(
        select(PersonalMemory)
        .where(
            PersonalMemory.id == memory_id,
            PersonalMemory.user_id == user_id,
            PersonalMemory.status != "replaced",
        )
        .with_for_update(of=PersonalMemory)
    )
