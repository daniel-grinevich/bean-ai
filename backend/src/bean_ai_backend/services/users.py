# STAND-IN for feat/bean-users-store. Delete this file at the merge and keep bean-users' version.
# Only the names this branch uses, with the types Daniel gave: User and set_forgejo_username.
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

if TYPE_CHECKING:
    from psycopg import AsyncConnection

STAND_IN = "stand-in from feat/forgejo-tools: bean-users' services/users.py replaces it"


@dataclass(frozen=True)
class User:
    id: UUID
    zitadel_sub: str
    email: str
    forgejo_username: str | None


async def set_forgejo_username(
    conn: "AsyncConnection", user_id: UUID, name: str
) -> None:
    raise NotImplementedError(STAND_IN)
