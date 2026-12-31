"""What bean remembers: facts about a user, and what it learned about doing their work.

Revision ID: 0004_memories
Revises: 0003_artifacts
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_memories"
down_revision: str | None = "0003_artifacts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "personal_memories",
        sa.Column(
            "id", sa.Uuid(), server_default=sa.func.gen_random_uuid(), nullable=False
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="personal_memories_pkey"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="personal_memories_user_id_fkey",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "user_id", "content", name="personal_memories_user_id_content_key"
        ),
        sa.CheckConstraint(
            "char_length(content) between 1 and 300",
            name="personal_memories_content_check",
        ),
    )
    op.create_table(
        "agent_memories",
        sa.Column(
            "id", sa.Uuid(), server_default=sa.func.gen_random_uuid(), nullable=False
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="agent_memories_pkey"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="agent_memories_user_id_fkey",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "user_id", "content", name="agent_memories_user_id_content_key"
        ),
        sa.CheckConstraint(
            "char_length(content) between 1 and 300",
            name="agent_memories_content_check",
        ),
    )


def downgrade() -> None:
    op.drop_table("agent_memories")
    op.drop_table("personal_memories")
