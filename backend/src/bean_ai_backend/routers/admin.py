"""Who can use what. Every route here is for admins only: main.py adds the check to the router, so a
new route can't be left open by mistake."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import APIRouter, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.auth import AdminDep
from ..core.config import settings
from ..core.database import Sessions, SessionsDep
from ..schemas.admin import (
    AccessChangeInfo,
    AccessReason,
    ConnectionInfo,
    GrantLevel,
    GroupGrantInfo,
    GroupInfo,
    NewGroup,
    Person,
    PersonAccess,
)
from ..services.access import access, admins, changes, connections, manage
from ..services.access.constants import EVERYONE
from ..services.access.errors import NotAllowed, NotFound

router = APIRouter(prefix="/admin")


@asynccontextmanager
async def transaction(sessions: Sessions) -> AsyncIterator[AsyncSession]:
    """One transaction, with the service's refusals as HTTP errors. Those roll it back."""
    try:
        async with sessions.begin() as session:
            yield session
    except NotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from None
    except NotAllowed as e:
        raise HTTPException(status_code=409, detail=str(e)) from None


def _group_info(detail: manage.GroupDetail) -> GroupInfo:
    return GroupInfo(
        id=detail.group.id,
        name=detail.group.name,
        is_everyone=detail.group.name == EVERYONE,
        member_ids=detail.member_ids,
        grants=[GroupGrantInfo.model_validate(g) for g in detail.grants],
    )


@router.get("/people")
async def list_people(sessions: SessionsDep) -> list[Person]:
    async with transaction(sessions) as session:
        return [Person.model_validate(p) for p in await manage.people(session)]


@router.get("/people/{user_id}")
async def get_person(user_id: UUID, sessions: SessionsDep) -> PersonAccess:
    """What they have, and where each part comes from."""
    async with transaction(sessions) as session:
        person = await manage.get_person(session, user_id)
        found = await access.reasons(session, user_id)
        return PersonAccess(
            person=Person.model_validate(person),
            reasons=[AccessReason.model_validate(r) for r in found],
        )


@router.put("/people/{user_id}/grants/{connection_id}", status_code=204)
async def give_person(
    user_id: UUID,
    connection_id: UUID,
    body: GrantLevel,
    admin: AdminDep,
    sessions: SessionsDep,
) -> None:
    async with transaction(sessions) as session:
        await manage.give_person(session, admin, user_id, connection_id, body.level)


@router.delete("/people/{user_id}/grants/{connection_id}", status_code=204)
async def take_from_person(
    user_id: UUID, connection_id: UUID, admin: AdminDep, sessions: SessionsDep
) -> None:
    """Takes away their own grant. What their groups give them stays."""
    async with transaction(sessions) as session:
        await manage.take_from_person(session, admin, user_id, connection_id)


@router.put("/people/{user_id}/admin", status_code=204)
async def make_admin(user_id: UUID, admin: AdminDep, sessions: SessionsDep) -> None:
    async with transaction(sessions) as session:
        person = await manage.get_person(session, user_id)
        await admins.make_admin(session, admin, person)


@router.delete("/people/{user_id}/admin", status_code=204)
async def remove_admin(user_id: UUID, admin: AdminDep, sessions: SessionsDep) -> None:
    async with transaction(sessions) as session:
        person = await manage.get_person(session, user_id)
        await admins.remove_admin(session, admin, person, settings.admin_zitadel_ids)


@router.get("/groups")
async def list_groups(sessions: SessionsDep) -> list[GroupInfo]:
    async with transaction(sessions) as session:
        return [_group_info(g) for g in await manage.groups(session)]


@router.post("/groups", status_code=201)
async def create_group(
    body: NewGroup, admin: AdminDep, sessions: SessionsDep
) -> GroupInfo:
    async with transaction(sessions) as session:
        group = await manage.create_group(session, admin, body.name)
        return _group_info(manage.GroupDetail(group, [], []))


@router.delete("/groups/{group_id}", status_code=204)
async def delete_group(group_id: UUID, admin: AdminDep, sessions: SessionsDep) -> None:
    async with transaction(sessions) as session:
        await manage.delete_group(session, admin, group_id)


@router.put("/groups/{group_id}/members/{user_id}", status_code=204)
async def add_member(
    group_id: UUID, user_id: UUID, admin: AdminDep, sessions: SessionsDep
) -> None:
    async with transaction(sessions) as session:
        await manage.add_member(session, admin, group_id, user_id)


@router.delete("/groups/{group_id}/members/{user_id}", status_code=204)
async def remove_member(
    group_id: UUID, user_id: UUID, admin: AdminDep, sessions: SessionsDep
) -> None:
    async with transaction(sessions) as session:
        await manage.remove_member(session, admin, group_id, user_id)


@router.put("/groups/{group_id}/grants/{connection_id}", status_code=204)
async def give_group(
    group_id: UUID,
    connection_id: UUID,
    body: GrantLevel,
    admin: AdminDep,
    sessions: SessionsDep,
) -> None:
    async with transaction(sessions) as session:
        await manage.give_group(session, admin, group_id, connection_id, body.level)


@router.delete("/groups/{group_id}/grants/{connection_id}", status_code=204)
async def take_from_group(
    group_id: UUID, connection_id: UUID, admin: AdminDep, sessions: SessionsDep
) -> None:
    async with transaction(sessions) as session:
        await manage.take_from_group(session, admin, group_id, connection_id)


@router.get("/connections")
async def list_connections(sessions: SessionsDep) -> list[ConnectionInfo]:
    async with transaction(sessions) as session:
        found = await connections.all_connections(session)
        return [ConnectionInfo.model_validate(c) for c in found]


@router.get("/changes")
async def list_changes(sessions: SessionsDep) -> list[AccessChangeInfo]:
    """The latest changes, newest first."""
    async with transaction(sessions) as session:
        return [
            AccessChangeInfo(
                id=c.change.id,
                changed_by=c.changed_by,
                action=c.change.action,
                target_kind=c.change.target_kind,
                target=c.change.target,
                detail=c.change.detail,
                created_at=c.change.created_at,
            )
            for c in await changes.latest(session)
        ]
