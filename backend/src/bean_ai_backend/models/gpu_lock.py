from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.database import Base
from .user import User


class GpuLock(Base):
    """Who picks the local model right now. Always exactly one row, added by its migration."""

    __tablename__ = "gpu_lock"
    __table_args__ = (
        # `id` can only be true and must be unique, so a second row is impossible.
        CheckConstraint("id", name="gpu_lock_id_check"),
        CheckConstraint("model_id <> ''", name="gpu_lock_model_id_check"),
        CheckConstraint(
            "holder_id is null or (model_id is not null and last_activity_at is not null)",
            name="gpu_lock_holder_check",
        ),
    )

    id: Mapped[bool] = mapped_column(primary_key=True, server_default=true())
    # None: nobody holds it.
    holder_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    # The id from models.yaml that was loaded last. Kept when the lock expires, so the next person
    # to pick it skips loading. None: unknown, so load it.
    model_id: Mapped[str | None]
    # The holder's last message. The lock is free once this is MODEL_LOCK_DURATION old.
    last_activity_at: Mapped[datetime | None]

    # Load it with selectinload; it never loads lazily.
    holder: Mapped[User | None] = relationship(lazy="raise")
