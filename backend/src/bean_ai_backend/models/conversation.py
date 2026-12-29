import json
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from pydantic_ai.messages import ModelMessage, ModelMessagesTypeAdapter
from sqlalchemy import Dialect, ForeignKey, Index, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from ..core.database import Base

if TYPE_CHECKING:
    from .message import Message


class ModelHistory(TypeDecorator[list[ModelMessage]]):
    impl = JSONB
    cache_ok = True

    def process_bind_param(
        self, value: list[ModelMessage] | None, dialect: Dialect
    ) -> Any:
        if value is None:
            return None
        return ModelMessagesTypeAdapter.dump_python(value, mode="json")

    def process_result_value(
        self, value: Any | None, dialect: Dialect
    ) -> list[ModelMessage] | None:
        if value is None:
            return None
        # Parsed as JSON text, not as Python objects, so binary parts decode from base64.
        return ModelMessagesTypeAdapter.validate_json(json.dumps(value))


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str]
    # What the agent needs to continue the conversation (includes tool calls, etc.).
    model_history: Mapped[list[ModelMessage]] = mapped_column(
        ModelHistory, server_default=text("'[]'")
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())

    # What the UI shows. Load it with selectinload; it never loads lazily.
    messages: Mapped[list["Message"]] = relationship(
        order_by="Message.position", lazy="raise", passive_deletes=True
    )


Index(
    "conversations_user_updated", Conversation.user_id, Conversation.updated_at.desc()
)
