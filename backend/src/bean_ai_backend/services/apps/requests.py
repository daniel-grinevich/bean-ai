"""Who asked bean for which app: one row per catalog PR (apps/<name>.json in Forgejo apps/catalog).

Use, from a tool (each step in its own `async with ctx.deps.sessions.begin() as session:` block, so
the 'opening' row is committed before Forgejo is called):

    request = await record_opening(session, user_id=..., name=..., template=..., description=...)
    # open the catalog PR in Forgejo
    await mark_open(session, request.id, pr_number=..., pr_url=...)   # or mark_failed(session, request.id, error=...)

If record_opening fails, don't open the PR: every catalog PR bean opens has a row.
"""

from uuid import UUID

from psycopg import errors
from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ...models.app_request import AppRequest, AppTemplate


class AppNameTaken(Exception):
    """Another request for this name is still opening, open or merged."""


class NotOpening(LookupError):
    """mark_open/mark_failed on a request that doesn't exist or is no longer 'opening'."""


async def record_opening(
    session: AsyncSession,
    *,
    user_id: UUID,
    name: str,
    template: AppTemplate,
    description: str,
    conversation_id: UUID | None = None,
) -> AppRequest:
    """Insert the request as 'opening', before the catalog PR exists. Raises AppNameTaken.

    A name or template the CHECK constraints refuse raises sqlalchemy.exc.IntegrityError.
    """
    stmt = (
        insert(AppRequest)
        .values(
            user_id=user_id,
            conversation_id=conversation_id,
            name=name,
            template=template,
            description=description,
            status="opening",
        )
        .returning(AppRequest)
    )
    try:
        return (await session.scalars(stmt)).one()
    except IntegrityError as e:
        if isinstance(e.orig, errors.UniqueViolation):
            raise AppNameTaken(name) from e
        raise


async def _update_opening(
    session: AsyncSession, request_id: UUID, **values: object
) -> AppRequest:
    stmt = (
        update(AppRequest)
        .where(AppRequest.id == request_id, AppRequest.status == "opening")
        .values(**values, updated_at=func.now())
        .returning(AppRequest)
    )
    request = (await session.scalars(stmt)).one_or_none()
    if request is None:
        raise NotOpening(request_id)
    return request


async def mark_open(
    session: AsyncSession, request_id: UUID, *, pr_number: int, pr_url: str
) -> AppRequest:
    """The catalog PR was opened. Raises NotOpening."""
    return await _update_opening(
        session,
        request_id,
        status="open",
        catalog_pr_number=pr_number,
        catalog_pr_url=pr_url,
    )


async def mark_failed(
    session: AsyncSession, request_id: UUID, *, error: str
) -> AppRequest:
    """Opening the catalog PR failed; `error` says why. Raises NotOpening."""
    return await _update_opening(session, request_id, status="failed", error=error)


async def list_for_user(session: AsyncSession, user_id: UUID) -> list[AppRequest]:
    """The user's app requests, newest first."""
    stmt = (
        select(AppRequest)
        .where(AppRequest.user_id == user_id)
        .order_by(AppRequest.created_at.desc())
    )
    return list(await session.scalars(stmt))
