from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from ..core.database import Base

Level = Literal["use", "control"]
ConnectionKind = Literal["tools", "model"]
ConnectionAuth = Literal["none", "shared", "per_user"]
AccessAction = Literal[
    "give",
    "take_away",
    "add_member",
    "remove_member",
    "create_group",
    "delete_group",
    "make_admin",
    "remove_admin",
]
TargetKind = Literal["person", "group"]


class Group(Base):
    """Some people who get the same connections. `everyone` is made by the migration: all users are
    in it, without rows in group_members."""

    __tablename__ = "groups"
    __table_args__ = (
        # Lowercase, so nobody can make a second "Everyone".
        CheckConstraint(
            "name ~ '^[a-z0-9][a-z0-9 _-]{0,49}$'", name="groups_name_check"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    name: Mapped[str] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class GroupMember(Base):
    __tablename__ = "group_members"
    __table_args__ = (Index("group_members_group", "group_id"),)

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    group_id: Mapped[UUID] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Connection(Base):
    """Something a person can be given: a plugin's tools, or a model. Nobody has it until granted."""

    __tablename__ = "connections"
    __table_args__ = (
        CheckConstraint("name <> ''", name="connections_name_check"),
        CheckConstraint("kind in ('tools', 'model')", name="connections_kind_check"),
        CheckConstraint("type <> ''", name="connections_type_check"),
        CheckConstraint(
            "auth in ('none', 'shared', 'per_user')", name="connections_auth_check"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    # For plugins, the folder's name.
    name: Mapped[str] = mapped_column(unique=True)
    description: Mapped[str] = mapped_column(server_default="")
    kind: Mapped[ConnectionKind] = mapped_column(Text)
    # How bean talks to it: openapi, mcp and so on. Not a closed set.
    type: Mapped[str]
    # Whose login it uses: nobody's, one for all of bean, or each person's own.
    auth: Mapped[ConnectionAuth] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class UserGrant(Base):
    __tablename__ = "user_grants"
    __table_args__ = (
        CheckConstraint("level in ('use', 'control')", name="user_grants_level_check"),
        Index("user_grants_connection", "connection_id"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    connection_id: Mapped[UUID] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), primary_key=True
    )
    level: Mapped[Level] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class GroupGrant(Base):
    __tablename__ = "group_grants"
    __table_args__ = (
        CheckConstraint("level in ('use', 'control')", name="group_grants_level_check"),
        Index("group_grants_connection", "connection_id"),
    )

    group_id: Mapped[UUID] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True
    )
    connection_id: Mapped[UUID] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), primary_key=True
    )
    level: Mapped[Level] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AccessChange(Base):
    """Who changed what someone can use, and when. Names are copied in, not linked, so the record
    still reads right after a group or connection is deleted. Rows are only ever added."""

    __tablename__ = "access_changes"
    __table_args__ = (
        CheckConstraint(
            "action in ('give', 'take_away', 'add_member', 'remove_member',"
            " 'create_group', 'delete_group', 'make_admin', 'remove_admin')",
            name="access_changes_action_check",
        ),
        CheckConstraint(
            "target_kind in ('person', 'group')",
            name="access_changes_target_kind_check",
        ),
        CheckConstraint("target <> ''", name="access_changes_target_check"),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    # The person themselves when the ADMIN_ZITADEL_IDS setting made them an admin.
    changed_by: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    action: Mapped[AccessAction] = mapped_column(Text)
    target_kind: Mapped[TargetKind] = mapped_column(Text)
    # The person's email or the group's name, at the time.
    target: Mapped[str]
    # What was given or taken away ("forgejo: use"), or the group someone joined or left.
    detail: Mapped[str] = mapped_column(server_default="")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


Index("access_changes_created", AccessChange.created_at.desc())
