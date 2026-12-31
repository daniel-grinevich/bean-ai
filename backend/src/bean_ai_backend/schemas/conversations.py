from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from .attachments import Attachment


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    # Which model id answered (assistant messages only).
    model: str | None = None
    # Files sent with it (user messages only).
    attachments: list[Attachment] = []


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
