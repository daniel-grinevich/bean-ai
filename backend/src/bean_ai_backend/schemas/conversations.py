from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from .attachments import Attachment
from .memories import MemoryNote


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    # Which model id answered (assistant messages only).
    model: str | None = None
    # Files sent with it (user messages only).
    attachments: list[Attachment] = []
    # What bean remembered with this reply (assistant messages only).
    memories: list[MemoryNote] = []


class ConversationSummary(BaseModel):
    id: UUID
    title: str
    updated_at: datetime
    message_count: int


class ConversationDetail(BaseModel):
    id: UUID
    title: str
    updated_at: datetime
    messages: list[ChatMessage]


class ConversationSearch(BaseModel):
    query: str = Field(max_length=200)


class ConversationMatch(BaseModel):
    id: UUID
    title: str
    updated_at: datetime
    # The newest message that matches, and the text around it. None: only the title matches.
    position: int | None
    snippet: str | None
