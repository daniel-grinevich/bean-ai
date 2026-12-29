from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, true
from sqlalchemy.orm import Mapped, mapped_column

from ..core.database import Base


class ArchivalMemory(Base):
    """Who picks the local model right now. Always exactly one row, added by its migration."""

    __tablename__ = "archivial_memory"
    __table_args__ = ()

    id: Mapped[bool] = mapped_column(primary_key=True, server_default=true())


class WorkingMemory(Base):
    __tablename__ = "working_memory"
    __table_args__ = ()

    id: Mapped[bool] = mapped_column(primary_key=True, server_default=true())
