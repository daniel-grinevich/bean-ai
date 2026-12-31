from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from ..core.database import Base


class PersonalMemory(Base):
    """A short fact about a user, in the prompt of every chat they have."""

    __tablename__ = "personal_memories"
    __table_args__ = (
        CheckConstraint(
            "char_length(content) between 1 and 300",
            name="personal_memories_content_check",
        ),
        UniqueConstraint("user_id", "content"),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    content: Mapped[str]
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
