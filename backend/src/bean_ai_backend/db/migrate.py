"""Applies db/migrations/*.sql in name order, each once, at server start (see main.lifespan).

Each file runs in its own transaction together with its row in schema_migrations, so a failing
file leaves nothing behind and the server doesn't start. Every transaction first takes one
transaction-level advisory lock, so two pods starting at once apply each file only once. The lock
is released when the transaction ends, on success and on failure alike.

Files are applied once and never re-read: change the schema with a new file, not by editing one.
"""

import logging
from pathlib import Path

from psycopg import AsyncConnection

logger = logging.getLogger("bean")

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
# Any fixed bigint; it only has to be the same in every bean process.
LOCK_KEY = 7_317_291_004
# Wait this long for another pod's migration before giving up (and failing the start).
LOCK_TIMEOUT = "30s"


async def _lock(conn: AsyncConnection) -> None:
    await conn.execute(f"set local lock_timeout = '{LOCK_TIMEOUT}'")
    await conn.execute("select pg_advisory_xact_lock(%s)", (LOCK_KEY,))


async def migrate(
    database_url: str, migrations_dir: Path = MIGRATIONS_DIR
) -> list[str]:
    """Apply the pending migrations; returns the names applied now (empty when up to date)."""
    files = sorted(migrations_dir.glob("*.sql"))
    applied_now: list[str] = []
    # autocommit, so each `transaction()` below is its own BEGIN/COMMIT.
    async with await AsyncConnection.connect(database_url, autocommit=True) as conn:
        async with conn.transaction():
            await _lock(conn)
            await conn.execute(
                "create table if not exists schema_migrations ("
                " name text primary key,"
                " applied_at timestamptz not null default now())"
            )
        for path in files:
            async with conn.transaction():
                await _lock(conn)
                cur = await conn.execute(
                    "select 1 from schema_migrations where name = %s", (path.name,)
                )
                if await cur.fetchone():
                    continue
                # No parameters, so psycopg sends the file as one multi-statement query.
                await conn.execute(path.read_text())
                await conn.execute(
                    "insert into schema_migrations (name) values (%s)", (path.name,)
                )
            applied_now.append(path.name)
            logger.info("Applied migration %s", path.name)
    logger.info(
        "Database schema is up to date (%d migrations, %d applied now)",
        len(files),
        len(applied_now),
    )
    return applied_now
