from datetime import date, datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    func,
    select,
    text,
)
from sqlalchemy.orm import Mapped, column_property, mapped_column

from ..core.database import Base

# replaced: an earlier wording of another fact, see MemoryReplacement.
MemoryStatus = Literal["kept", "declined", "replaced"]
# same: the facts said the same thing. outdated: a newer fact made an older one wrong.
ReplacedBecause = Literal["same", "outdated"]
# checked: compared with the user's other facts. left_alone: the user undid a merge of it.
TidyMarkKind = Literal["checked", "left_alone"]


class MemoryEnd(Base):
    """The last day a fact is true, for facts that end. After it the fact isn't in the prompt."""

    __tablename__ = "memory_ends"

    memory_id: Mapped[UUID] = mapped_column(
        ForeignKey("personal_memories.id", ondelete="CASCADE"), primary_key=True
    )
    ends_on: Mapped[date] = mapped_column(Date)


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
            "status in ('kept', 'declined', 'replaced')",
            name="personal_memories_status_check",
        ),
        # A replaced wording may come back as a new fact.
        Index(
            "personal_memories_current",
            "user_id",
            "content",
            unique=True,
            postgresql_where=text("status <> 'replaced'"),
        ),
        Index("personal_memories_message", "message_id"),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    content: Mapped[str]
    status: Mapped[MemoryStatus] = mapped_column(Text, server_default="kept")
    # The reply it is shown under. Null: older than this column, made by the nightly tidying, or the
    # chat is deleted.
    message_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    # Read-only: to change it, change the MemoryEnd. None: the fact has no end.
    ends_on: Mapped[date | None] = column_property(
        select(MemoryEnd.ends_on)
        .where(MemoryEnd.memory_id == id)
        .correlate_except(MemoryEnd)
        .scalar_subquery()
    )


class MemoryReplacement(Base):
    """An earlier wording of a fact: `new` took the place of `old`. Undoing it brings `old` back."""

    __tablename__ = "memory_replacements"
    __table_args__ = (
        CheckConstraint(
            "reason in ('same', 'outdated')", name="memory_replacements_reason_check"
        ),
        CheckConstraint("old_id <> new_id", name="memory_replacements_ids_check"),
        Index("memory_replacements_new", "new_id"),
    )

    old_id: Mapped[UUID] = mapped_column(
        ForeignKey("personal_memories.id", ondelete="CASCADE"), primary_key=True
    )
    new_id: Mapped[UUID] = mapped_column(
        ForeignKey("personal_memories.id", ondelete="CASCADE")
    )
    reason: Mapped[ReplacedBecause] = mapped_column(Text)
    replaced_at: Mapped[datetime] = mapped_column(server_default=func.now())


class TidyMark(Base):
    """What the nightly tidying knows about a fact. No mark: the fact is new to it."""

    __tablename__ = "memory_tidy_marks"
    __table_args__ = (
        CheckConstraint(
            "mark in ('checked', 'left_alone')", name="memory_tidy_marks_mark_check"
        ),
    )

    memory_id: Mapped[UUID] = mapped_column(
        ForeignKey("personal_memories.id", ondelete="CASCADE"), primary_key=True
    )
    mark: Mapped[TidyMarkKind] = mapped_column(Text)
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
