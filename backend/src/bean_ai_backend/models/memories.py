from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from ..core.database import Base

MemoryStatus = Literal["kept", "declined"]


class PersonalMemory(Base):
    """A short fact about a user. Kept ones are in the prompt of every chat they have; declined ones
    stay here so bean doesn't ask again."""

    __tablename__ = "personal_memories"
    __table_args__ = (
        CheckConstraint(
            "char_length(content) between 1 and 300",
            name="personal_memories_content_check",
        ),
        CheckConstraint(
            "status in ('kept', 'declined')",
            name="personal_memories_status_check",
        ),
        UniqueConstraint("user_id", "content"),
        Index("personal_memories_message", "message_id"),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    content: Mapped[str]
    status: Mapped[MemoryStatus] = mapped_column(Text, server_default="kept")
    # The reply it is shown under. Null: older than this column, or the chat is deleted.
    message_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AgentMemory(Base):
    """Something bean learned about doing the work, from one user's chats and only for that user."""

    __tablename__ = "agent_memories"
    __table_args__ = (
        CheckConstraint(
            "char_length(content) between 1 and 300",
            name="agent_memories_content_check",
        ),
        UniqueConstraint("user_id", "content"),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    content: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
