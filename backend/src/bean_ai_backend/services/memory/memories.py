"""What bean remembers between chats, always scoped to one user."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ...models.memories import AgentMemory, PersonalMemory
from .constants import MAX_MEMORY_LENGTH, MAX_TOTAL_CHARS

# user: a fact about the person. work: something bean learned about doing a task for them.
About = Literal["user", "work"]
TABLES: dict[About, type[PersonalMemory] | type[AgentMemory]] = {
    "user": PersonalMemory,
    "work": AgentMemory,
}


class MemoryNotSaved(ValueError):
    """The message says what to do differently, for the model."""


@dataclass
class Memories:
    user: list[PersonalMemory]
    work: list[AgentMemory]


async def load(session: AsyncSession, user_id: UUID) -> Memories:
    """Everything bean remembers for this user, oldest first."""
    user = await session.scalars(
        select(PersonalMemory)
        .where(PersonalMemory.user_id == user_id)
        .order_by(PersonalMemory.created_at, PersonalMemory.id)
    )
    work = await session.scalars(
        select(AgentMemory)
        .where(AgentMemory.user_id == user_id)
        .order_by(AgentMemory.created_at, AgentMemory.id)
    )
    return Memories(user=list(user), work=list(work))


async def write(
    session: AsyncSession, user_id: UUID, about: About, content: str
) -> None:
    """Save one memory; saving the same one twice keeps one. Raises MemoryNotSaved."""
    # One line, so a memory can't pretend to be a new section of the prompt.
    content = " ".join(content.split())
    if not content:
        raise MemoryNotSaved("The memory is empty.")
    if len(content) > MAX_MEMORY_LENGTH:
        raise MemoryNotSaved(
            f"That's {len(content)} characters; the limit is {MAX_MEMORY_LENGTH}. "
            "Save the one fact that matters."
        )
    table = TABLES[about]
    used = await session.scalar(
        select(func.coalesce(func.sum(func.char_length(table.content)), 0)).where(
            table.user_id == user_id
        )
    )
    if (used or 0) + len(content) > MAX_TOTAL_CHARS:
        raise MemoryNotSaved(
            f"Memory about the {about} is full ({used} of {MAX_TOTAL_CHARS} characters). "
            "Forget what no longer matters, or merge similar memories into one, first."
        )
    await session.execute(
        insert(table)
        .values(user_id=user_id, content=content)
        .on_conflict_do_nothing(index_elements=["user_id", "content"])
    )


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
