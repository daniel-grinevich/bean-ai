"""Who may use what: groups, connections, grants, admins, and a record of every change.

Revision ID: 0007_access
Revises: 0006_message_chunks
Create Date: 2027-01-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_access"
down_revision: str | None = "0006_message_chunks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _id() -> sa.Column:
    return sa.Column(
        "id", sa.Uuid(), server_default=sa.func.gen_random_uuid(), primary_key=True
    )


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        server_default=sa.func.now(),
        nullable=False,
    )


def _key(name: str, parent: str) -> sa.Column:
    return sa.Column(
        name,
        sa.Uuid(),
        sa.ForeignKey(f"{parent}.id", ondelete="CASCADE"),
        primary_key=True,
    )


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("is_admin", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_table(
        "groups",
        _id(),
        sa.Column("name", sa.Text(), nullable=False, unique=True),
        _created_at(),
        sa.CheckConstraint(
            "name ~ '^[a-z0-9][a-z0-9 _-]{0,49}$'", name="groups_name_check"
        ),
    )
    op.execute("insert into groups (name) values ('everyone')")
    op.create_table(
        "group_members",
        _key("user_id", "users"),
        _key("group_id", "groups"),
        _created_at(),
    )
    op.create_index("group_members_group", "group_members", ["group_id"])
    op.create_table(
        "connections",
        _id(),
        sa.Column("name", sa.Text(), nullable=False, unique=True),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("auth", sa.Text(), nullable=False),
        _created_at(),
        sa.CheckConstraint("name <> ''", name="connections_name_check"),
        sa.CheckConstraint("kind in ('tools', 'model')", name="connections_kind_check"),
        sa.CheckConstraint("type <> ''", name="connections_type_check"),
        sa.CheckConstraint(
            "auth in ('none', 'shared', 'per_user')", name="connections_auth_check"
        ),
    )
    for table, owner, parent in (
        ("user_grants", "user_id", "users"),
        ("group_grants", "group_id", "groups"),
    ):
        op.create_table(
            table,
            _key(owner, parent),
            _key("connection_id", "connections"),
            sa.Column("level", sa.Text(), nullable=False),
            _created_at(),
            sa.CheckConstraint(
                "level in ('use', 'control')", name=f"{table}_level_check"
            ),
        )
        op.create_index(f"{table}_connection", table, ["connection_id"])
    op.create_table(
        "access_changes",
        _id(),
        sa.Column(
            "changed_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("target_kind", sa.Text(), nullable=False),
        sa.Column("target", sa.Text(), nullable=False),
        sa.Column("detail", sa.Text(), server_default="", nullable=False),
        _created_at(),
        sa.CheckConstraint(
            "action in ('give', 'take_away', 'add_member', 'remove_member',"
            " 'create_group', 'delete_group', 'make_admin', 'remove_admin')",
            name="access_changes_action_check",
        ),
        sa.CheckConstraint(
            "target_kind in ('person', 'group')",
            name="access_changes_target_kind_check",
        ),
        sa.CheckConstraint("target <> ''", name="access_changes_target_check"),
    )
    op.create_index(
        "access_changes_created", "access_changes", [sa.text("created_at DESC")]
    )


def downgrade() -> None:
    op.drop_table("access_changes")
    op.drop_table("group_grants")
    op.drop_table("user_grants")
    op.drop_table("connections")
    op.drop_table("group_members")
    op.drop_table("groups")
    op.drop_column("users", "is_admin")
