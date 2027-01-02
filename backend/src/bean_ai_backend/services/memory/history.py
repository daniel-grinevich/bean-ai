"""The earlier wordings of a user's facts."""

from collections import defaultdict
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...models.memories import MemoryReplacement, PersonalMemory


@dataclass(frozen=True)
class Earlier:
    fact: PersonalMemory
    link: MemoryReplacement


class History:
    def __init__(self, rows: list[Earlier]) -> None:
        self._replaced_by: defaultdict[UUID, list[Earlier]] = defaultdict(list)
        for row in rows:
            self._replaced_by[row.link.new_id].append(row)

    def last_change(self, memory_id: UUID) -> list[Earlier]:
        """The facts this one directly took the place of: what an undo brings back."""
        return self._replaced_by[memory_id]

    def before(self, memory_id: UUID) -> list[Earlier]:
        """Every earlier wording, also of those it replaced, newest change first."""
        found: list[Earlier] = []
        todo = [memory_id]
        while todo:
            direct = self.last_change(todo.pop())
            found += direct
            todo += [e.fact.id for e in direct]
        return sorted(found, key=lambda e: e.link.replaced_at, reverse=True)


async def load_history(session: AsyncSession, user_id: UUID) -> History:
    rows = await session.execute(
        select(PersonalMemory, MemoryReplacement)
        .join(MemoryReplacement, MemoryReplacement.old_id == PersonalMemory.id)
        .where(PersonalMemory.user_id == user_id)
        .order_by(PersonalMemory.created_at, PersonalMemory.id)
    )
    return History([Earlier(fact, link) for fact, link in rows])
