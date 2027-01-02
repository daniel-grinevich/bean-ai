"""A user can decline what bean remembered about them, under the reply that shows it.

Revision ID: 0005_decline_memories
Revises: 0004_memories
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_decline_memories"
down_revision: str | None = "0004_memories"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "personal_memories",
        sa.Column("status", sa.Text(), server_default="kept", nullable=False),
    )
    op.create_check_constraint(
        "personal_memories_status_check",
        "personal_memories",
        "status in ('kept', 'declined')",
    )
    op.add_column("personal_memories", sa.Column("message_id", sa.Uuid()))
    op.create_foreign_key(
        "personal_memories_message_id_fkey",
        "personal_memories",
        "messages",
        ["message_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("personal_memories_message", "personal_memories", ["message_id"])


def downgrade() -> None:
    op.execute("delete from personal_memories where status = 'declined'")
    op.drop_column("personal_memories", "message_id")
    op.drop_column("personal_memories", "status")
