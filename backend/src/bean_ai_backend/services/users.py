from dataclasses import dataclass
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import class_row


class UserNotFound(LookupError):
    pass


@dataclass(frozen=True)
class User:
    """The logged-in person, as a row of `users`. In tools: `ctx.deps.user`."""

    id: UUID
    # Zitadel's `sub` (oauth2-proxy's X-Forwarded-User).
    zitadel_sub: str
    email: str
    # None until resolved from Forgejo (an `apps` org member with this email).
    forgejo_username: str | None


async def upsert_from_identity(conn: AsyncConnection, sub: str, email: str) -> User:
    """The user with this Zitadel sub, created on first sight; keeps email and last_seen_at current."""
    async with conn.cursor(row_factory=class_row(User)) as cur:
        await cur.execute(
            """
            insert into users (zitadel_sub, email) values (%s, %s)
            on conflict (zitadel_sub) do update
              set email = excluded.email, last_seen_at = now()
            returning id, zitadel_sub, email, forgejo_username
            """,
            (sub, email),
        )
        user = await cur.fetchone()
    assert user is not None  # insert … returning always returns the row
    return user


async def set_forgejo_username(
    conn: AsyncConnection, user_id: UUID, forgejo_username: str | None
) -> None:
    """Store (or clear, with None) the user's Forgejo username. Raises UserNotFound.

    A username another bean user already has raises psycopg.errors.UniqueViolation.
    """
    cur = await conn.execute(
        "update users set forgejo_username = %s where id = %s",
        (forgejo_username, user_id),
    )
    if cur.rowcount != 1:
        raise UserNotFound(user_id)
