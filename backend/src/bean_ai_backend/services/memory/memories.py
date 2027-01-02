"""What bean remembers between chats, always scoped to one user."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import and_, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ...models.memories import AgentMemory, PersonalMemory
from .constants import MAX_MEMORY_LENGTH, MAX_TOTAL_CHARS, SECRET_WORDS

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


@dataclass
class Memories:
    user: list[PersonalMemory]
    work: list[AgentMemory]


async def load(session: AsyncSession, user_id: UUID) -> Memories:
    """Everything bean remembers for this user, oldest first."""
    user = await session.scalars(
        select(PersonalMemory)
        .where(PersonalMemory.user_id == user_id, PersonalMemory.status == "kept")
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


async def every_fact(session: AsyncSession, user_id: UUID) -> list[str]:
    """All facts bean ever noted about the user, also declined ones: what it shouldn't bring up again."""
    return list(
        await session.scalars(
            select(PersonalMemory.content).where(PersonalMemory.user_id == user_id)
        )
    )


async def write(
    session: AsyncSession, user_id: UUID, about: About, content: str
) -> UUID | None:
    """Save one memory; saving the same one twice keeps one. Raises MemoryNotSaved.

    Returns the id of a new fact about the user, to show it under the reply.
    """
    # One line, so a memory can't pretend to be a new section of the prompt.
    content = " ".join(content.split())
    if not content:
        raise MemoryEmpty
    if len(content) > MAX_MEMORY_LENGTH:
        raise MemoryTooLong(len(content))
    if SECRET_WORDS.search(content):
        raise MemoryIsSecret
    table = TABLES[about]
    mine = table.user_id == user_id
    if table is PersonalMemory:
        mine = and_(mine, PersonalMemory.status != "declined")
    used = await session.scalar(
        select(func.coalesce(func.sum(func.char_length(table.content)), 0)).where(mine)
    )
    if (used or 0) + len(content) > MAX_TOTAL_CHARS:
        raise MemoryFull(used or 0)
    if about == "work":
        await session.execute(
            insert(AgentMemory)
            .values(user_id=user_id, content=content)
            .on_conflict_do_nothing(index_elements=["user_id", "content"])
        )
        return None
    return await session.scalar(
        insert(PersonalMemory)
        .values(user_id=user_id, content=content)
        # Declined before, and now it comes up again.
        .on_conflict_do_update(
            index_elements=["user_id", "content"],
            set_={"status": "kept", "created_at": func.now()},
            where=PersonalMemory.status == "declined",
        )
        .returning(PersonalMemory.id)
    )


async def show_on(
    session: AsyncSession, user_id: UUID, ids: Sequence[UUID], message_id: UUID
) -> list[PersonalMemory]:
    """Show these facts under the reply; returns the ones that are still there."""
    if not ids:
        return []
    return list(
        await session.scalars(
            update(PersonalMemory)
            .where(PersonalMemory.id.in_(ids), PersonalMemory.user_id == user_id)
            .values(message_id=message_id)
            .returning(PersonalMemory)
        )
    )


async def decline(session: AsyncSession, user_id: UUID, memory_id: UUID) -> bool:
    """Stop using a fact, and don't learn it again; False if the user has none with this id."""
    declined = await session.scalar(
        update(PersonalMemory)
        .where(PersonalMemory.id == memory_id, PersonalMemory.user_id == user_id)
        .values(status="declined")
        .returning(PersonalMemory.id)
    )
    return declined is not None


async def forget(session: AsyncSession, user_id: UUID, memory_id: UUID) -> bool:
    """Delete the user's memory; False if they have none with this id."""
    for table in TABLES.values():
        deleted = await session.scalar(
            delete(table)
            .where(table.id == memory_id, table.user_id == user_id)
            .returning(table.id)
        )
        if deleted is not None:
            return True
    return False
