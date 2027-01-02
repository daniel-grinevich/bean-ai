from datetime import datetime
from typing import TYPE_CHECKING, Literal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.database import Base

if TYPE_CHECKING:
    from .artifact import Artifact
    from .memories import PersonalMemory

Role = Literal["user", "assistant"]


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint("conversation_id", "position"),
        CheckConstraint("position >= 0", name="messages_position_check"),
        CheckConstraint("role in ('user', 'assistant')", name="messages_role_check"),
        # Assistant messages say which model answered; user messages never do.
        CheckConstraint(
            "(role = 'assistant') = (model is not null)", name="messages_check"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    position: Mapped[int]
    role: Mapped[Role] = mapped_column(Text)
    content: Mapped[str]
    model: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    # The attached files. Load them with selectinload; written by services/chat/conversations.py.
    artifacts: Mapped[list["Artifact"]] = relationship(
        secondary="message_artifacts",
        order_by="Artifact.created_at",
        lazy="raise",
        viewonly=True,
    )
    # What bean remembered with this reply. Load them with selectinload.
    memories: Mapped[list["PersonalMemory"]] = relationship(
        order_by="PersonalMemory.created_at", lazy="raise", viewonly=True
    )
