# STAND-IN for feat/bean-users-store. Delete this file at the merge and keep bean-users' version.
# The signatures are this branch's guess (bean-users hadn't written them yet); the merge has to
# match the call sites in agent/tools/apps.py to whatever bean-users chose.
from typing import TYPE_CHECKING
from uuid import UUID

if TYPE_CHECKING:
    from psycopg import AsyncConnection

STAND_IN = (
    "stand-in from feat/forgejo-tools: bean-users' services/app_requests.py replaces it"
)


async def record_opening(
    conn: "AsyncConnection",
    *,
    user_id: UUID,
    name: str,
    template: str,
    description: str,
) -> UUID:
    """Insert an app_requests row in state 'opening'; return its id. Runs before any Forgejo write."""
    raise NotImplementedError(STAND_IN)


async def mark_open(
    conn: "AsyncConnection", request_id: UUID, *, pr_number: int, pr_url: str
) -> None:
    raise NotImplementedError(STAND_IN)


async def mark_failed(
    conn: "AsyncConnection", request_id: UUID, *, reason: str
) -> None:
    raise NotImplementedError(STAND_IN)
