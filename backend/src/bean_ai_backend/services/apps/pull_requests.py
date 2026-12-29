"""PRs bean-bot opened on code repos (apps/<name> and others) on someone's behalf.

Catalog PRs (apps/catalog) are app_requests, not rows here. Use, from a tool (each step in its own
`async with ctx.deps.sessions.begin() as session:` block, so the 'opening' row is committed before
Forgejo is called):

    pr = await record_opening(session, user_id=..., repo_owner="apps", repo_name=..., head_branch=...)
    # open the PR in Forgejo
    await mark_open(session, pr.id, pr_number=..., pr_url=...)   # or mark_failed(session, pr.id, error=...)

If record_opening fails, don't open the PR: every PR bean opens has a row.
"""

from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ...models.pull_request import AgentPullRequest


class NotOpening(LookupError):
    """mark_open/mark_failed on a PR row that doesn't exist or is no longer 'opening'."""


async def record_opening(
    session: AsyncSession,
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
    stmt = (
        insert(AgentPullRequest)
        .values(
            user_id=user_id,
            conversation_id=conversation_id,
            app_request_id=app_request_id,
            repo_owner=repo_owner,
            repo_name=repo_name,
            head_branch=head_branch,
            base_branch=base_branch,
            status="opening",
        )
        .returning(AgentPullRequest)
    )
    return (await session.scalars(stmt)).one()


async def _update_opening(
    session: AsyncSession, pr_id: UUID, **values: object
) -> AgentPullRequest:
    stmt = (
        update(AgentPullRequest)
        .where(AgentPullRequest.id == pr_id, AgentPullRequest.status == "opening")
        .values(**values, updated_at=func.now())
        .returning(AgentPullRequest)
    )
    pr = (await session.scalars(stmt)).one_or_none()
    if pr is None:
        raise NotOpening(pr_id)
    return pr


async def mark_open(
    session: AsyncSession, pr_id: UUID, *, pr_number: int, pr_url: str
) -> AgentPullRequest:
    """The PR was opened in Forgejo. Raises NotOpening."""
    return await _update_opening(
        session, pr_id, status="open", pr_number=pr_number, pr_url=pr_url
    )


async def mark_failed(
    session: AsyncSession, pr_id: UUID, *, error: str
) -> AgentPullRequest:
    """Opening the PR failed; `error` says why. Raises NotOpening."""
    return await _update_opening(session, pr_id, status="failed", error=error)


async def list_for_user(session: AsyncSession, user_id: UUID) -> list[AgentPullRequest]:
    """The user's PRs, newest first."""
    stmt = (
        select(AgentPullRequest)
        .where(AgentPullRequest.user_id == user_id)
        .order_by(AgentPullRequest.created_at.desc())
    )
    return list(await session.scalars(stmt))
