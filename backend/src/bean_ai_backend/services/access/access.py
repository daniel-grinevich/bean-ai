"""What a person may use. Worked out once, when their message arrives."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import case, literal, null, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...models.access import (
    Connection,
    Group,
    GroupGrant,
    GroupMember,
    Level,
    UserGrant,
)
from ...models.user import User
from .constants import EVERYONE

Source = Literal["direct", "group", "everyone"]


@dataclass(frozen=True)
class Reason:
    """One grant that gives a person a connection."""

    connection_id: UUID
    connection: str
    level: Level
    source: Source
    # The group's name; None for a direct grant.
    group: str | None


async def reasons(session: AsyncSession, user_id: UUID) -> list[Reason]:
    """Every grant that reaches this user. None at all for a user who isn't in the database."""
    direct = (
        select(
            Connection.id,
            Connection.name,
            UserGrant.level,
            literal("direct"),
            null(),
        )
        .join(UserGrant, UserGrant.connection_id == Connection.id)
        .where(UserGrant.user_id == user_id)
    )
    member_of = select(GroupMember.group_id).where(GroupMember.user_id == user_id)
    through_groups = (
        select(
            Connection.id,
            Connection.name,
            GroupGrant.level,
            case((Group.name == EVERYONE, "everyone"), else_="group"),
            Group.name,
        )
        .join(GroupGrant, GroupGrant.connection_id == Connection.id)
        .join(Group, Group.id == GroupGrant.group_id)
        .where(
            or_(Group.name == EVERYONE, Group.id.in_(member_of)),
            # `everyone` means everyone in the database, not any id.
            select(User.id).where(User.id == user_id).exists(),
        )
    )
    rows = await session.execute(direct.union_all(through_groups))
    found = [Reason(*row) for row in rows]
    return sorted(found, key=lambda r: (r.connection, r.source, r.group or ""))


def highest(found: list[Reason]) -> dict[str, Level]:
    levels: dict[str, Level] = {}
    for reason in found:
        if reason.level == "control" or reason.connection not in levels:
            levels[reason.connection] = reason.level
    return levels


async def work_out(session: AsyncSession, user_id: UUID) -> dict[str, Level]:
    """The names of the connections this user has, with their level: their own grants, their groups'
    and `everyone`'s. The highest level wins. Anything not in here doesn't exist for them."""
    return highest(await reasons(session, user_id))
