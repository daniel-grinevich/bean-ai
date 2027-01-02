from uuid import UUID

from pydantic import BaseModel, ConfigDict


class MemoryNote(BaseModel):
    """One thing bean remembers."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    content: str


class MemoryList(BaseModel):
    """Everything bean has stored in memory for one user."""

    # Facts about the user, and what bean learned about doing their work: both in every prompt.
    user: list[MemoryNote]
    work: list[MemoryNote]
    # Facts the user took back. Not used, only kept so bean doesn't learn them again.
    declined: list[MemoryNote]
