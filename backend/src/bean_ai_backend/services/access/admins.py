"""Who is an admin. An admin manages people; it gives them no connections by itself."""

import logging

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ...models.user import User
from .changes import record
from .errors import NotAllowed

logger = logging.getLogger(__name__)


async def _set(session: AsyncSession, person: User, *, is_admin: bool) -> bool:
    """False if it was like that already, also when someone else just did it."""
    changed = await session.scalar(
        update(User)
        .where(User.id == person.id, User.is_admin != is_admin)
        .values(is_admin=is_admin)
        .returning(User.id)
        .execution_options(synchronize_session=False)
    )
    await session.refresh(person)
    return changed is not None


async def make_admin_from_settings(session: AsyncSession, person: User) -> None:
    if await _set(session, person, is_admin=True):
        record(session, person, "make_admin", person, "ADMIN_ZITADEL_IDS")
        logger.warning("user %s is now an admin, from ADMIN_ZITADEL_IDS", person.id)


async def make_admin(session: AsyncSession, by: User, person: User) -> None:
    if await _set(session, person, is_admin=True):
        record(session, by, "make_admin", person)


async def remove_admin(
    session: AsyncSession, by: User, person: User, always_admins: list[str]
) -> None:
    """Raises NotAllowed for the last admin, and for one from ADMIN_ZITADEL_IDS, who would be an
    admin again on their next request."""
    if person.zitadel_sub in always_admins:
        raise NotAllowed(
            "This admin is set in ADMIN_ZITADEL_IDS. Take them out of that setting first."
        )
    # Locked, so two admins removing each other at the same moment can't leave none.
    admins = await session.scalars(
        select(User.id).where(User.is_admin).order_by(User.id).with_for_update()
    )
    if set(admins) <= {person.id}:
        raise NotAllowed("Bean needs at least one admin.")
    if await _set(session, person, is_admin=False):
        record(session, by, "remove_admin", person)
