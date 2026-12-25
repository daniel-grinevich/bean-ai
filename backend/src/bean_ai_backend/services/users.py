from uuid import UUID

from psycopg import errors
from sqlalchemy import func, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.user import User


class UserNotFound(LookupError):
    pass


class ForgejoUsernameTaken(Exception):
    """Another bean user already has this Forgejo username."""


async def upsert_from_identity(session: AsyncSession, sub: str, email: str) -> User:
    """The user with this Zitadel sub, created on first sight; keeps email and last_seen_at current."""
    stmt = insert(User).values(zitadel_sub=sub, email=email)
    stmt = stmt.on_conflict_do_update(
        index_elements=[User.zitadel_sub],
        set_={"email": stmt.excluded.email, "last_seen_at": func.now()},
    ).returning(User)
    result = await session.scalars(stmt, execution_options={"populate_existing": True})
    return result.one()


async def set_forgejo_username(
    session: AsyncSession, user_id: UUID, forgejo_username: str | None
) -> None:
    """Store (or clear, with None) the user's Forgejo username. Raises UserNotFound, ForgejoUsernameTaken."""
    stmt = (
        update(User)
        .where(User.id == user_id)
        .values(forgejo_username=forgejo_username)
        .returning(User.id)
    )
    try:
        updated = await session.scalar(stmt)
    except IntegrityError as e:
        if isinstance(e.orig, errors.UniqueViolation):
            raise ForgejoUsernameTaken(forgejo_username) from e
        raise
    if updated is None:
        raise UserNotFound(user_id)
