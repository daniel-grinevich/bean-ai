"""The server-sent events of POST /api/chat: start, deltas, maybe memory, then done or error."""

from typing import ClassVar, Literal
from uuid import UUID

from pydantic import BaseModel

from .memories import MemoryNote


class StartEvent(BaseModel):
    name: ClassVar[Literal["start"]] = "start"
    conversation_id: UUID
    model: str


class DeltaEvent(BaseModel):
    name: ClassVar[Literal["delta"]] = "delta"
    text: str


class ErrorEvent(BaseModel):
    name: ClassVar[Literal["error"]] = "error"
    # Shown to the user.
    message: str


class MemoryEvent(BaseModel):
    """What bean remembered from the message. Only sent if there is something to say."""

    name: ClassVar[Literal["memory"]] = "memory"
    saved: list[MemoryNote]
    # Shown to the user.
    problem: str | None = None


class DoneEvent(BaseModel):
    name: ClassVar[Literal["done"]] = "done"


ChatEvent = StartEvent | DeltaEvent | ErrorEvent | MemoryEvent | DoneEvent
