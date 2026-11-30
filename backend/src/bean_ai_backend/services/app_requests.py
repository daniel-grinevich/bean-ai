"""Who asked bean for which app: one row per catalog PR (apps/<name>.json in Forgejo apps/catalog).

Use, from a tool (each step in its own `async with ctx.deps.db.connection() as conn:` block, so
the 'opening' row is committed before Forgejo is called):

    request = await record_opening(conn, user_id=..., name=..., template=..., description=...)
    # open the catalog PR in Forgejo
    await mark_open(conn, request.id, pr_number=..., pr_url=...)   # or mark_failed(conn, request.id, error=...)

If record_opening fails, don't open the PR: every catalog PR bean opens has a row.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from psycopg import AsyncConnection, errors
from psycopg.rows import class_row

AppTemplate = Literal["template-static", "template-dynamic", "template-tanstack"]
Status = Literal["opening", "failed", "open", "merged", "closed"]


class AppNameTaken(Exception):
    """Another request for this name is still opening, open or merged."""


class NotOpening(LookupError):
    """mark_open/mark_failed on a request that doesn't exist or is no longer 'opening'."""


@dataclass(frozen=True)
class AppRequest:
    id: UUID
    user_id: UUID
    conversation_id: UUID | None
    name: str
    template: AppTemplate
    description: str
    status: Status
    catalog_pr_number: int | None
    catalog_pr_url: str | None
    error: str | None
    created_at: datetime
    updated_at: datetime


_COLUMNS = (
    "id, user_id, conversation_id, name, template, description, status,"
    " catalog_pr_number, catalog_pr_url, error, created_at, updated_at"
)


async def _one(conn: AsyncConnection, query: str, params: tuple) -> AppRequest | None:
    async with conn.cursor(row_factory=class_row(AppRequest)) as cur:
        await cur.execute(query, params)
        return await cur.fetchone()


async def record_opening(
    conn: AsyncConnection,
    *,
    user_id: UUID,
    name: str,
    template: AppTemplate,
    description: str,
    conversation_id: UUID | None = None,
) -> AppRequest:
    """Insert the request as 'opening', before the catalog PR exists. Raises AppNameTaken.

    A name or template the CHECK constraints refuse raises psycopg.errors.CheckViolation.
    """
    try:
        request = await _one(
            conn,
            f"insert into app_requests (user_id, conversation_id, name, template, description, status)"
            f" values (%s, %s, %s, %s, %s, 'opening') returning {_COLUMNS}",
            (user_id, conversation_id, name, template, description),
        )
    except errors.UniqueViolation as e:
        raise AppNameTaken(name) from e
    assert request is not None  # insert … returning always returns the row
    return request


async def mark_open(
    conn: AsyncConnection, request_id: UUID, *, pr_number: int, pr_url: str
) -> AppRequest:
    """The catalog PR was opened. Raises NotOpening."""
    request = await _one(
        conn,
        f"update app_requests set status = 'open', catalog_pr_number = %s, catalog_pr_url = %s,"
        f" updated_at = now() where id = %s and status = 'opening' returning {_COLUMNS}",
        (pr_number, pr_url, request_id),
    )
    if request is None:
        raise NotOpening(request_id)
    return request


async def mark_failed(
    conn: AsyncConnection, request_id: UUID, *, error: str
) -> AppRequest:
    """Opening the catalog PR failed; `error` says why. Raises NotOpening."""
    request = await _one(
        conn,
        f"update app_requests set status = 'failed', error = %s, updated_at = now()"
        f" where id = %s and status = 'opening' returning {_COLUMNS}",
        (error, request_id),
    )
    if request is None:
        raise NotOpening(request_id)
    return request


async def list_for_user(conn: AsyncConnection, user_id: UUID) -> list[AppRequest]:
    """The user's app requests, newest first."""
    async with conn.cursor(row_factory=class_row(AppRequest)) as cur:
        await cur.execute(
            f"select {_COLUMNS} from app_requests where user_id = %s order by created_at desc",
            (user_id,),
        )
        return await cur.fetchall()
