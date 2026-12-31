"""The server-sent events of POST /api/chat: start, then deltas, then done or error."""

from typing import ClassVar, Literal
from uuid import UUID

from pydantic import BaseModel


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


class DoneEvent(BaseModel):
    name: ClassVar[Literal["done"]] = "done"


ChatEvent = StartEvent | DeltaEvent | ErrorEvent | DoneEvent
