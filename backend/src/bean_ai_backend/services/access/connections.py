"""The list of things people can be given."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ...models.access import Connection, ConnectionAuth, ConnectionKind


@dataclass(frozen=True)
class NewConnection:
    name: str
    description: str
    kind: ConnectionKind
    type: str
    auth: ConnectionAuth


async def ensure_connections(
    session: AsyncSession, wanted: Sequence[NewConnection]
) -> list[str]:
    """Adds the ones whose name isn't in the database yet, and returns those names. For startup.

    Never changes a row that is there, and never grants anything: a new connection is off for
    everyone, admins included, until an admin turns it on.
    """
    if not wanted:
        return []
    added = await session.scalars(
        insert(Connection)
        .values(
            [
                {
                    "name": c.name,
                    "description": c.description,
                    "kind": c.kind,
                    "type": c.type,
                    "auth": c.auth,
                }
                for c in wanted
            ]
        )
        # Pods can start at the same time.
        .on_conflict_do_nothing(index_elements=[Connection.name])
        .returning(Connection.name)
    )
    return list(added)


async def all_connections(session: AsyncSession) -> Sequence[Connection]:
    return (await session.scalars(select(Connection).order_by(Connection.name))).all()
