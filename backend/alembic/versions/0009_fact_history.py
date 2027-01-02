"""Facts about a user keep their earlier wordings, can end, and remember if they were tidied.

Revision ID: 0009_fact_history
Revises: 0006_message_chunks
Create Date: 2027-01-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_fact_history"
down_revision: str | None = "0006_message_chunks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("personal_memories_status_check", "personal_memories")
    op.create_check_constraint(
        "personal_memories_status_check",
        "personal_memories",
        "status in ('kept', 'declined', 'replaced')",
    )
    # A replaced wording may come back as a new fact, so only current facts are unique.
    op.drop_constraint("personal_memories_user_id_content_key", "personal_memories")
    op.create_index(
        "personal_memories_current",
        "personal_memories",
        ["user_id", "content"],
        unique=True,
        postgresql_where=sa.text("status <> 'replaced'"),
    )
    op.create_table(
        "memory_replacements",
        sa.Column("old_id", sa.Uuid(), nullable=False),
        sa.Column("new_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "replaced_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("old_id", name="memory_replacements_pkey"),
        sa.ForeignKeyConstraint(
            ["old_id"],
            ["personal_memories.id"],
            name="memory_replacements_old_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["new_id"],
            ["personal_memories.id"],
            name="memory_replacements_new_id_fkey",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "reason in ('same', 'outdated')", name="memory_replacements_reason_check"
        ),
        sa.CheckConstraint("old_id <> new_id", name="memory_replacements_ids_check"),
    )
    op.create_index("memory_replacements_new", "memory_replacements", ["new_id"])
    op.create_table(
        "memory_ends",
        sa.Column("memory_id", sa.Uuid(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint("memory_id", name="memory_ends_pkey"),
        sa.ForeignKeyConstraint(
            ["memory_id"],
            ["personal_memories.id"],
            name="memory_ends_memory_id_fkey",
            ondelete="CASCADE",
        ),
    )
    op.create_table(
        "memory_tidy_marks",
        sa.Column("memory_id", sa.Uuid(), nullable=False),
        sa.Column("mark", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("memory_id", name="memory_tidy_marks_pkey"),
        sa.ForeignKeyConstraint(
            ["memory_id"],
            ["personal_memories.id"],
            name="memory_tidy_marks_memory_id_fkey",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "mark in ('checked', 'left_alone')", name="memory_tidy_marks_mark_check"
        ),
    )


def downgrade() -> None:
    op.drop_table("memory_tidy_marks")
    op.drop_table("memory_ends")
    op.drop_table("memory_replacements")
    op.execute("delete from personal_memories where status = 'replaced'")
    op.drop_index("personal_memories_current", "personal_memories")
    op.create_unique_constraint(
        "personal_memories_user_id_content_key",
        "personal_memories",
        ["user_id", "content"],
    )
    op.drop_constraint("personal_memories_status_check", "personal_memories")
    op.create_check_constraint(
        "personal_memories_status_check",
        "personal_memories",
        "status in ('kept', 'declined')",
    )
