"""The GPU lock: one row saying who picks the local model.

Revision ID: 0002_gpu_lock
Revises: 0001_baseline
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_gpu_lock"
down_revision: str | None = "0001_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "gpu_lock",
        sa.Column("id", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("holder_id", sa.Uuid(), nullable=True),
        sa.Column("model_id", sa.Text(), nullable=True),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="gpu_lock_pkey"),
        sa.ForeignKeyConstraint(
            ["holder_id"],
            ["users.id"],
            name="gpu_lock_holder_id_fkey",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint("id", name="gpu_lock_id_check"),
        sa.CheckConstraint("model_id <> ''", name="gpu_lock_model_id_check"),
        sa.CheckConstraint(
            "holder_id is null or (model_id is not null and last_activity_at is not null)",
            name="gpu_lock_holder_check",
        ),
    )
    op.execute("insert into gpu_lock default values")


def downgrade() -> None:
    op.drop_table("gpu_lock")
