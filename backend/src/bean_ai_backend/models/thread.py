"""What bean keeps about one chat besides its messages: long tool results, a note, and summaries.

All of it belongs to a conversation, and through that to one user.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from ..core.database import Base


class ToolResult(Base):
    """A tool's full answer that was too long for the prompt. The model knows it by its number."""

    __tablename__ = "tool_results"
    __table_args__ = (
        CheckConstraint("number >= 1", name="tool_results_number_check"),
        CheckConstraint("tool <> ''", name="tool_results_tool_check"),
        CheckConstraint(
            "size > 0 and size = char_length(content)", name="tool_results_size_check"
        ),
        UniqueConstraint("conversation_id", "number"),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    # Counts up within the chat.
    number: Mapped[int]
    tool: Mapped[str]
    content: Mapped[str]
    # In characters.
    size: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class ChatNote(Base):
    """Bean's own note on one chat. No row: it hasn't written one."""

    __tablename__ = "chat_notes"
    __table_args__ = (
        CheckConstraint(
            "char_length(content) between 1 and 2000", name="chat_notes_content_check"
        ),
    )

    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True
    )
    content: Mapped[str]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


class ChatSummary(Base):
    """Stands in for the messages from `first_position` to `last_position` in the prompt. The messages
    themselves stay as they are."""

    __tablename__ = "chat_summaries"
    __table_args__ = (
        CheckConstraint(
            "first_position >= 0 and last_position >= first_position",
            name="chat_summaries_range_check",
        ),
        CheckConstraint(
            "char_length(content) between 1 and 5000",
            name="chat_summaries_content_check",
        ),
        CheckConstraint(
            "char_length(headline) between 1 and 300",
            name="chat_summaries_headline_check",
        ),
        UniqueConstraint("conversation_id", "first_position"),
        UniqueConstraint("conversation_id", "last_position"),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    # messages.position, both included.
    first_position: Mapped[int]
    last_position: Mapped[int]
    content: Mapped[str]
    # One line, shown instead of the content once there are many summaries.
    headline: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
