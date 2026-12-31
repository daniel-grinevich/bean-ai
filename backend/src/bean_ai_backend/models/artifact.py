from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from ..core.database import Base

# Why a file exists. Who may see it is separate (UserArtifact), and so is where it was used
# (MessageArtifact). To add a kind: here, the CHECK below, and a migration that replaces it.
#   upload        a user attached it
#   agent_output  an agent made it for a user, like a report they asked for
#   agent_record  an agent made it for tracking; no user owns it
ArtifactKind = Literal["upload", "agent_output", "agent_record"]


class Artifact(Base):
    """One stored file. The bytes are in S3 under `storage_key`; who may see it is in UserArtifact."""

    __tablename__ = "artifacts"
    __table_args__ = (
        CheckConstraint(
            "kind in ('upload', 'agent_output', 'agent_record')",
            name="artifacts_kind_check",
        ),
        CheckConstraint("storage_key <> ''", name="artifacts_storage_key_check"),
        CheckConstraint("filename <> ''", name="artifacts_filename_check"),
        CheckConstraint("content_type <> ''", name="artifacts_content_type_check"),
        CheckConstraint("size > 0", name="artifacts_size_check"),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    kind: Mapped[ArtifactKind] = mapped_column(Text)
    storage_key: Mapped[str] = mapped_column(unique=True)
    filename: Mapped[str]
    # Worked out from the bytes, never taken from the browser.
    content_type: Mapped[str]
    size: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class UserArtifact(Base):
    """The one user who may see a file. A file without a row here is visible to nobody."""

    __tablename__ = "user_artifacts"

    artifact_id: Mapped[UUID] = mapped_column(
        ForeignKey("artifacts.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))


class MessageArtifact(Base):
    """A file attached to a message."""

    __tablename__ = "message_artifacts"

    message_id: Mapped[UUID] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True
    )
    # No cascade: a file in use can't be deleted.
    artifact_id: Mapped[UUID] = mapped_column(
        ForeignKey("artifacts.id"), primary_key=True
    )


Index("user_artifacts_user", UserArtifact.user_id)
Index("message_artifacts_artifact", MessageArtifact.artifact_id)
