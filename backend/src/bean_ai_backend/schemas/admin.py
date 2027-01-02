from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, StringConstraints

from ..models.access import (
    AccessAction,
    ConnectionAuth,
    ConnectionKind,
    Level,
    TargetKind,
)


class Person(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    is_admin: bool
    last_seen_at: datetime


class AccessReason(BaseModel):
    """One grant that gives someone a connection."""

    model_config = ConfigDict(from_attributes=True)

    connection_id: UUID
    connection: str
    level: Level
    source: Literal["direct", "group", "everyone"]
    # The group's name; null for a direct grant.
    group: str | None


class PersonAccess(BaseModel):
    """What someone has and why. The highest level of a connection is the one that counts."""

    person: Person
    reasons: list[AccessReason]


class ConnectionInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str
    kind: ConnectionKind
    type: str
    auth: ConnectionAuth


class GroupGrantInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    connection_id: UUID
    level: Level


class GroupInfo(BaseModel):
    id: UUID
    name: str
    # The built-in group all users are in. Its members aren't listed, and it can't be deleted.
    is_everyone: bool
    member_ids: list[UUID]
    grants: list[GroupGrantInfo]


class NewGroup(BaseModel):
    name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, pattern=r"^[a-z0-9][a-z0-9 _-]{0,49}$"
        ),
        # Not to_lower: that runs after the pattern, which would refuse "Navi".
        BeforeValidator(lambda v: v.lower() if isinstance(v, str) else v),
    ]


class GrantLevel(BaseModel):
    level: Level


class AccessChangeInfo(BaseModel):
    id: UUID
    # Their email now.
    changed_by: str
    action: AccessAction
    target_kind: TargetKind
    target: str
    detail: str
    created_at: datetime
