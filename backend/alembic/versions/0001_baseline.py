"""Baseline: users, conversations, messages, app requests and bean's pull requests.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_baseline"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES = "('opening', 'failed', 'open', 'merged', 'closed')"
SHIPPED = "('open', 'merged', 'closed')"


def _id() -> sa.Column:
    return sa.Column(
        "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
    )


def _timestamp(name: str) -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        server_default=sa.text("now()"),
        nullable=False,
    )


def upgrade() -> None:
    op.create_table(
        "users",
        _id(),
        sa.Column("zitadel_sub", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("forgejo_username", sa.Text(), nullable=True),
        _timestamp("created_at"),
        _timestamp("last_seen_at"),
        sa.PrimaryKeyConstraint("id", name="users_pkey"),
        sa.UniqueConstraint("zitadel_sub", name="users_zitadel_sub_key"),
        sa.CheckConstraint("zitadel_sub <> ''", name="users_zitadel_sub_check"),
        sa.CheckConstraint("email <> ''", name="users_email_check"),
        sa.CheckConstraint(
            "forgejo_username ~ '^[A-Za-z0-9._-]+$'",
            name="users_forgejo_username_check",
        ),
    )
    op.create_index(
        "users_forgejo_username_key",
        "users",
        [sa.text("lower(forgejo_username)")],
        unique=True,
    )

    op.create_table(
        "conversations",
        _id(),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column(
            "model_history",
            postgresql.JSONB(),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.PrimaryKeyConstraint("id", name="conversations_pkey"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="conversations_user_id_fkey",
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "conversations_user_updated",
        "conversations",
        ["user_id", sa.text("updated_at DESC")],
    )

    op.create_table(
        "messages",
        _id(),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=True),
        _timestamp("created_at"),
        sa.PrimaryKeyConstraint("id", name="messages_pkey"),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name="messages_conversation_id_fkey",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "conversation_id", "position", name="messages_conversation_id_position_key"
        ),
        sa.CheckConstraint("position >= 0", name="messages_position_check"),
        sa.CheckConstraint("role in ('user', 'assistant')", name="messages_role_check"),
        sa.CheckConstraint(
            "(role = 'assistant') = (model is not null)", name="messages_check"
        ),
    )

    op.create_table(
        "app_requests",
        _id(),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("template", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("catalog_pr_number", sa.Integer(), nullable=True),
        sa.Column("catalog_pr_url", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.PrimaryKeyConstraint("id", name="app_requests_pkey"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="app_requests_user_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name="app_requests_conversation_id_fkey",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "name ~ '^[a-z]([a-z0-9-]{0,28}[a-z0-9])?$'", name="app_requests_name_check"
        ),
        sa.CheckConstraint(
            "template in ('template-static', 'template-dynamic', 'template-tanstack')",
            name="app_requests_template_check",
        ),
        sa.CheckConstraint(f"status in {STATUSES}", name="app_requests_status_check"),
        sa.CheckConstraint(
            "catalog_pr_number > 0", name="app_requests_catalog_pr_number_check"
        ),
        sa.CheckConstraint(
            f"(status in {SHIPPED})"
            " = (catalog_pr_number is not null and catalog_pr_url is not null)",
            name="app_requests_check",
        ),
        sa.CheckConstraint(
            "(status = 'failed') = (error is not null)", name="app_requests_check1"
        ),
    )
    op.create_index(
        "app_requests_live_name",
        "app_requests",
        ["name"],
        unique=True,
        postgresql_where=sa.text("status <> 'failed' and status <> 'closed'"),
    )
    op.create_index(
        "app_requests_user",
        "app_requests",
        ["user_id", sa.text("created_at DESC")],
    )

    op.create_table(
        "agent_pull_requests",
        _id(),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=True),
        sa.Column("app_request_id", sa.Uuid(), nullable=True),
        sa.Column("repo_owner", sa.Text(), nullable=False),
        sa.Column("repo_name", sa.Text(), nullable=False),
        sa.Column("head_branch", sa.Text(), nullable=False),
        sa.Column(
            "base_branch", sa.Text(), server_default=sa.text("'main'"), nullable=False
        ),
        sa.Column("pr_number", sa.Integer(), nullable=True),
        sa.Column("pr_url", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.PrimaryKeyConstraint("id", name="agent_pull_requests_pkey"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="agent_pull_requests_user_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name="agent_pull_requests_conversation_id_fkey",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["app_request_id"],
            ["app_requests.id"],
            name="agent_pull_requests_app_request_id_fkey",
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint(
            "repo_owner",
            "repo_name",
            "pr_number",
            name="agent_pull_requests_repo_owner_repo_name_pr_number_key",
        ),
        sa.CheckConstraint(
            "repo_owner <> ''", name="agent_pull_requests_repo_owner_check"
        ),
        sa.CheckConstraint(
            "repo_name <> ''", name="agent_pull_requests_repo_name_check"
        ),
        sa.CheckConstraint(
            "head_branch <> ''", name="agent_pull_requests_head_branch_check"
        ),
        sa.CheckConstraint(
            "base_branch <> ''", name="agent_pull_requests_base_branch_check"
        ),
        sa.CheckConstraint("pr_number > 0", name="agent_pull_requests_pr_number_check"),
        sa.CheckConstraint(
            f"status in {STATUSES}", name="agent_pull_requests_status_check"
        ),
        sa.CheckConstraint(
            f"(status in {SHIPPED}) = (pr_number is not null and pr_url is not null)",
            name="agent_pull_requests_check",
        ),
        sa.CheckConstraint(
            "(status = 'failed') = (error is not null)",
            name="agent_pull_requests_check1",
        ),
    )
    op.create_index(
        "agent_pull_requests_user",
        "agent_pull_requests",
        ["user_id", sa.text("created_at DESC")],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "The baseline can't be downgraded: that would drop every table and its data."
    )
