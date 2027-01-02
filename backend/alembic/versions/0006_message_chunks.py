"""Vectors of past messages, so bean can find them by meaning.

Revision ID: 0006_message_chunks
Revises: 0005_decline_memories
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision: str = "0006_message_chunks"
down_revision: str | None = "0005_decline_memories"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "message_chunks",
        sa.Column(
            "id", sa.Uuid(), server_default=sa.func.gen_random_uuid(), primary_key=True
        ),
        sa.Column(
            "message_id",
            sa.Uuid(),
            sa.ForeignKey("messages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("embedder", sa.Text(), nullable=False),
        sa.Column("start_at", sa.Integer(), nullable=False),
        sa.Column("end_at", sa.Integer(), nullable=False),
        # real[], not pgvector: no database image to change, and exact search is fast enough
        # (0.5 s for 5,000 pieces of one user).
        sa.Column("vector", ARRAY(sa.REAL()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "start_at >= 0 and end_at > start_at", name="message_chunks_range_check"
        ),
        sa.UniqueConstraint("message_id", "embedder", "start_at"),
    )


def downgrade() -> None:
    op.drop_table("message_chunks")
