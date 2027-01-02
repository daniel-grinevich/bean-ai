from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    REAL,
    CheckConstraint,
    ForeignKey,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from ..core.database import Base


class MessageChunk(Base):
    """A piece of a message and its vector, for finding it by meaning.

    Can always be made again from the messages, so it is safe to empty this table.
    """

    __tablename__ = "message_chunks"
    __table_args__ = (
        CheckConstraint(
            "start_at >= 0 and end_at > start_at", name="message_chunks_range_check"
        ),
        UniqueConstraint("message_id", "embedder", "start_at"),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    message_id: Mapped[UUID] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE")
    )
    # Which model made the vector. With another one, every message is embedded again.
    embedder: Mapped[str]
    # The piece is content[start_at:end_at], in characters.
    start_at: Mapped[int]
    end_at: Mapped[int]
    vector: Mapped[list[float]] = mapped_column(ARRAY(REAL))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
