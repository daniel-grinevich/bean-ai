"""PRs bean-bot opened on code repos (apps/<name> and others) on someone's behalf.

Catalog PRs (apps/catalog) are app_requests, not rows here. Use, from a tool (each step in its own
`async with ctx.deps.db.connection() as conn:` block, so the 'opening' row is committed before
Forgejo is called):

    pr = await record_opening(conn, user_id=..., repo_owner="apps", repo_name=..., head_branch=...)
    # open the PR in Forgejo
    await mark_open(conn, pr.id, pr_number=..., pr_url=...)   # or mark_failed(conn, pr.id, error=...)

If record_opening fails, don't open the PR: every PR bean opens has a row.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import class_row

Status = Literal["opening", "failed", "open", "merged", "closed"]


class NotOpening(LookupError):
    """mark_open/mark_failed on a PR row that doesn't exist or is no longer 'opening'."""


@dataclass(frozen=True)
class AgentPullRequest:
    id: UUID
    user_id: UUID
    conversation_id: UUID | None
    app_request_id: UUID | None
    repo_owner: str
    repo_name: str
    head_branch: str
    base_branch: str
    pr_number: int | None
    pr_url: str | None
    status: Status
    error: str | None
    created_at: datetime
    updated_at: datetime


_COLUMNS = (
    "id, user_id, conversation_id, app_request_id, repo_owner, repo_name, head_branch,"
    " base_branch, pr_number, pr_url, status, error, created_at, updated_at"
)


async def _one(
    conn: AsyncConnection, query: str, params: tuple
) -> AgentPullRequest | None:
    async with conn.cursor(row_factory=class_row(AgentPullRequest)) as cur:
        await cur.execute(query, params)
        return await cur.fetchone()


async def record_opening(
    conn: AsyncConnection,
    *,
    user_id: UUID,
    repo_owner: str,
    repo_name: str,
    head_branch: str,
    base_branch: str = "main",
    conversation_id: UUID | None = None,
    app_request_id: UUID | None = None,
) -> AgentPullRequest:
    """Insert the PR as 'opening', before it exists in Forgejo."""
    pr = await _one(
        conn,
        "insert into agent_pull_requests (user_id, conversation_id, app_request_id, repo_owner,"
        " repo_name, head_branch, base_branch, status)"
        f" values (%s, %s, %s, %s, %s, %s, %s, 'opening') returning {_COLUMNS}",
        (
            user_id,
            conversation_id,
            app_request_id,
            repo_owner,
            repo_name,
            head_branch,
            base_branch,
        ),
    )
    assert pr is not None  # insert … returning always returns the row
    return pr


async def mark_open(
    conn: AsyncConnection, pr_id: UUID, *, pr_number: int, pr_url: str
) -> AgentPullRequest:
    """The PR was opened in Forgejo. Raises NotOpening."""
    pr = await _one(
        conn,
        f"update agent_pull_requests set status = 'open', pr_number = %s, pr_url = %s,"
        f" updated_at = now() where id = %s and status = 'opening' returning {_COLUMNS}",
        (pr_number, pr_url, pr_id),
    )
    if pr is None:
        raise NotOpening(pr_id)
    return pr


async def mark_failed(
    conn: AsyncConnection, pr_id: UUID, *, error: str
) -> AgentPullRequest:
    """Opening the PR failed; `error` says why. Raises NotOpening."""
    pr = await _one(
        conn,
        f"update agent_pull_requests set status = 'failed', error = %s, updated_at = now()"
        f" where id = %s and status = 'opening' returning {_COLUMNS}",
        (error, pr_id),
    )
    if pr is None:
        raise NotOpening(pr_id)
    return pr


async def list_for_user(conn: AsyncConnection, user_id: UUID) -> list[AgentPullRequest]:
    """The user's PRs, newest first."""
    async with conn.cursor(row_factory=class_row(AgentPullRequest)) as cur:
        await cur.execute(
            f"select {_COLUMNS} from agent_pull_requests where user_id = %s order by created_at desc",
            (user_id,),
        )
        return await cur.fetchall()
