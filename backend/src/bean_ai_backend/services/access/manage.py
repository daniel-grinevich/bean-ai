"""What admins change: groups, who is in them, and grants. Every change is recorded (changes.py).

The caller has checked that `by` is an admin (core.auth.AdminDep).
"""

from collections import defaultdict
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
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
from .changes import record
from .constants import EVERYONE
from .errors import NotAllowed, NotFound


@dataclass(frozen=True)
class GroupDetail:
    group: Group
    member_ids: list[UUID]
    grants: list[GroupGrant]


async def people(session: AsyncSession) -> list[User]:
    return list(await session.scalars(select(User).order_by(User.email, User.id)))


async def get_person(session: AsyncSession, user_id: UUID) -> User:
    person = await session.get(User, user_id)
    if person is None:
        raise NotFound("Person not found")
    return person


async def groups(session: AsyncSession) -> list[GroupDetail]:
    """`everyone` first. Its member list is empty, because it has no rows in group_members."""
    found = await session.scalars(
        select(Group).order_by(Group.name != EVERYONE, Group.name)
    )
    members: dict[UUID, list[UUID]] = defaultdict(list)
    for member in await session.scalars(select(GroupMember)):
        members[member.group_id].append(member.user_id)
    grants: dict[UUID, list[GroupGrant]] = defaultdict(list)
    for grant in await session.scalars(select(GroupGrant)):
        grants[grant.group_id].append(grant)
    return [GroupDetail(g, members[g.id], grants[g.id]) for g in found]


async def _get_group(session: AsyncSession, group_id: UUID) -> Group:
    group = await session.get(Group, group_id)
    if group is None:
        raise NotFound("Group not found")
    return group


async def _get_normal_group(session: AsyncSession, group_id: UUID) -> Group:
    group = await _get_group(session, group_id)
    if group.name == EVERYONE:
        raise NotAllowed("All users are always in this group.")
    return group


async def _get_connection(session: AsyncSession, connection_id: UUID) -> Connection:
    connection = await session.get(Connection, connection_id)
    if connection is None:
        raise NotFound("Connection not found")
    return connection


async def create_group(session: AsyncSession, by: User, name: str) -> Group:
    group = await session.scalar(
        insert(Group)
        .values(name=name)
        .on_conflict_do_nothing(index_elements=[Group.name])
        .returning(Group)
    )
    if group is None:
        raise NotAllowed("There is already a group with that name.")
    record(session, by, "create_group", group)
    return group


async def delete_group(session: AsyncSession, by: User, group_id: UUID) -> None:
    """Its members lose what it gave them."""
    group = await _get_normal_group(session, group_id)
    record(session, by, "delete_group", group)
    await session.execute(delete(Group).where(Group.id == group_id))


async def add_member(
    session: AsyncSession, by: User, group_id: UUID, user_id: UUID
) -> None:
    group = await _get_normal_group(session, group_id)
    person = await get_person(session, user_id)
    added = await session.scalar(
        insert(GroupMember)
        .values(group_id=group_id, user_id=user_id)
        .on_conflict_do_nothing()
        .returning(GroupMember.user_id)
    )
    if added is not None:
        record(session, by, "add_member", person, group.name)


async def remove_member(
    session: AsyncSession, by: User, group_id: UUID, user_id: UUID
) -> None:
    group = await _get_normal_group(session, group_id)
    person = await get_person(session, user_id)
    removed = await session.scalar(
        delete(GroupMember)
        .where(GroupMember.group_id == group_id, GroupMember.user_id == user_id)
        .returning(GroupMember.user_id)
    )
    if removed is not None:
        record(session, by, "remove_member", person, group.name)


async def give_person(
    session: AsyncSession, by: User, user_id: UUID, connection_id: UUID, level: Level
) -> None:
    """Gives it, or changes the level of what they were given before."""
    person = await get_person(session, user_id)
    connection = await _get_connection(session, connection_id)
    stmt = insert(UserGrant).values(
        user_id=user_id, connection_id=connection_id, level=level
    )
    changed = await session.scalar(
        stmt.on_conflict_do_update(
            index_elements=[UserGrant.user_id, UserGrant.connection_id],
            set_={"level": stmt.excluded.level},
            where=UserGrant.level != stmt.excluded.level,
        ).returning(UserGrant.level)
    )
    if changed is not None:
        record(session, by, "give", person, f"{connection.name}: {level}")


async def give_group(
    session: AsyncSession, by: User, group_id: UUID, connection_id: UUID, level: Level
) -> None:
    group = await _get_group(session, group_id)
    connection = await _get_connection(session, connection_id)
    stmt = insert(GroupGrant).values(
        group_id=group_id, connection_id=connection_id, level=level
    )
    changed = await session.scalar(
        stmt.on_conflict_do_update(
            index_elements=[GroupGrant.group_id, GroupGrant.connection_id],
            set_={"level": stmt.excluded.level},
            where=GroupGrant.level != stmt.excluded.level,
        ).returning(GroupGrant.level)
    )
    if changed is not None:
        record(session, by, "give", group, f"{connection.name}: {level}")


async def take_from_person(
    session: AsyncSession, by: User, user_id: UUID, connection_id: UUID
) -> None:
    """Only their own grant. They keep it if a group gives it to them too."""
    person = await get_person(session, user_id)
    connection = await _get_connection(session, connection_id)
    level = await session.scalar(
        delete(UserGrant)
        .where(UserGrant.user_id == user_id, UserGrant.connection_id == connection_id)
        .returning(UserGrant.level)
    )
    if level is not None:
        record(session, by, "take_away", person, f"{connection.name}: {level}")


async def take_from_group(
    session: AsyncSession, by: User, group_id: UUID, connection_id: UUID
) -> None:
    group = await _get_group(session, group_id)
    connection = await _get_connection(session, connection_id)
    level = await session.scalar(
        delete(GroupGrant)
        .where(
            GroupGrant.group_id == group_id, GroupGrant.connection_id == connection_id
        )
        .returning(GroupGrant.level)
    )
    if level is not None:
        record(session, by, "take_away", group, f"{connection.name}: {level}")
