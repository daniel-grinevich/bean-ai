from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from ..models.memories import ReplacedBecause


class MemoryNote(BaseModel):
    """One thing bean remembers."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    content: str
    # The last day it is true. None: it has no end.
    ends_on: date | None = None


class EarlierWording(BaseModel):
    """A fact that the nightly tidying replaced."""

    content: str
    reason: ReplacedBecause
    replaced_at: datetime


class MemoryFact(MemoryNote):
    """A fact about the user, with what it said before. With earlier wordings, it can be undone."""

    # Newest change first.
    earlier: list[EarlierWording]


class MemoryList(BaseModel):
    """Everything bean has stored in memory for one user."""

    # Facts about the user, and what bean learned about doing their work: both in every prompt.
    user: list[MemoryFact]
    work: list[MemoryNote]
    # Facts the user took back. Not used, only kept so bean doesn't learn them again.
    declined: list[MemoryFact]
    # Facts whose last day has passed. Not used any more.
    expired: list[MemoryFact]
