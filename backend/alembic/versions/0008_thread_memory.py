"""Long tool results, a note per chat, and summaries of older messages.

Revision ID: 0008_thread_memory
Revises: 0006_message_chunks
Create Date: 2027-01-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_thread_memory"
down_revision: str | None = "0006_message_chunks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _id() -> sa.Column[object]:
    return sa.Column(
        "id", sa.Uuid(), server_default=sa.func.gen_random_uuid(), primary_key=True
    )


def _conversation_id(primary_key: bool = False) -> sa.Column[object]:
    return sa.Column(
        "conversation_id",
        sa.Uuid(),
        sa.ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        primary_key=primary_key,
    )


def _now(name: str) -> sa.Column[object]:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        server_default=sa.func.now(),
        nullable=False,
    )


def upgrade() -> None:
    op.create_table(
        "tool_results",
        _id(),
        _conversation_id(),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("tool", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        _now("created_at"),
        sa.CheckConstraint("number >= 1", name="tool_results_number_check"),
        sa.CheckConstraint("tool <> ''", name="tool_results_tool_check"),
        sa.CheckConstraint(
            "size > 0 and size = char_length(content)", name="tool_results_size_check"
        ),
        sa.UniqueConstraint("conversation_id", "number"),
    )
    op.create_table(
        "chat_notes",
        _conversation_id(primary_key=True),
        sa.Column("content", sa.Text(), nullable=False),
        _now("updated_at"),
        sa.CheckConstraint(
            "char_length(content) between 1 and 2000", name="chat_notes_content_check"
        ),
    )
    op.create_table(
        "chat_summaries",
        _id(),
        _conversation_id(),
        sa.Column("first_position", sa.Integer(), nullable=False),
        sa.Column("last_position", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("headline", sa.Text(), nullable=False),
        _now("created_at"),
        sa.CheckConstraint(
            "first_position >= 0 and last_position >= first_position",
            name="chat_summaries_range_check",
        ),
        sa.CheckConstraint(
            "char_length(content) between 1 and 5000",
            name="chat_summaries_content_check",
        ),
        sa.CheckConstraint(
            "char_length(headline) between 1 and 300",
            name="chat_summaries_headline_check",
        ),
        sa.UniqueConstraint("conversation_id", "first_position"),
        sa.UniqueConstraint("conversation_id", "last_position"),
    )


def downgrade() -> None:
    op.drop_table("chat_summaries")
    op.drop_table("chat_notes")
    op.drop_table("tool_results")
