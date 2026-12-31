"""Stored files: what they are, who may see them, and which messages they are attached to.

Revision ID: 0003_artifacts
Revises: 0002_gpu_lock
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_artifacts"
down_revision: str | None = "0002_gpu_lock"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "artifacts",
        sa.Column(
            "id", sa.Uuid(), server_default=sa.func.gen_random_uuid(), nullable=False
        ),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("content_type", sa.Text(), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="artifacts_pkey"),
        sa.UniqueConstraint("storage_key", name="artifacts_storage_key_key"),
        sa.CheckConstraint(
            "kind in ('upload', 'agent_output', 'agent_record')",
            name="artifacts_kind_check",
        ),
        sa.CheckConstraint("storage_key <> ''", name="artifacts_storage_key_check"),
        sa.CheckConstraint("filename <> ''", name="artifacts_filename_check"),
        sa.CheckConstraint("content_type <> ''", name="artifacts_content_type_check"),
        sa.CheckConstraint("size > 0", name="artifacts_size_check"),
    )
    op.create_table(
        "user_artifacts",
        sa.Column("artifact_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("artifact_id", name="user_artifacts_pkey"),
        sa.ForeignKeyConstraint(
            ["artifact_id"],
            ["artifacts.id"],
            name="user_artifacts_artifact_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="user_artifacts_user_id_fkey",
            ondelete="CASCADE",
        ),
    )
    op.create_index("user_artifacts_user", "user_artifacts", ["user_id"])
    op.create_table(
        "message_artifacts",
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("artifact_id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint(
            "message_id", "artifact_id", name="message_artifacts_pkey"
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["messages.id"],
            name="message_artifacts_message_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["artifact_id"],
            ["artifacts.id"],
            name="message_artifacts_artifact_id_fkey",
        ),
    )
    op.create_index("message_artifacts_artifact", "message_artifacts", ["artifact_id"])


def downgrade() -> None:
    op.drop_table("message_artifacts")
    op.drop_table("user_artifacts")
    op.drop_table("artifacts")
