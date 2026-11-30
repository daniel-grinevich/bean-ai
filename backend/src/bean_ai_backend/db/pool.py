from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, Request
from psycopg_pool import AsyncConnectionPool

# How long to wait for the database at start, and for a free connection per request.
TIMEOUT_SECONDS = 10.0


@asynccontextmanager
async def open_pool(database_url: str) -> AsyncIterator[AsyncConnectionPool]:
    """The server's connection pool, open for the `async with` block (main.lifespan).

    Fails closed: if the database can't be reached within TIMEOUT_SECONDS, this raises and the
    server doesn't start. Each connection is checked before it is handed out, so a Postgres
    restart costs one reconnect instead of an error.
    """
    pool = AsyncConnectionPool(
        database_url,
        min_size=1,
        max_size=5,
        timeout=TIMEOUT_SECONDS,
        check=AsyncConnectionPool.check_connection,
        open=False,
    )
    await pool.open(wait=True, timeout=TIMEOUT_SECONDS)
    try:
        yield pool
    finally:
        await pool.close()


def get_pool(request: Request) -> AsyncConnectionPool:
    return request.app.state.pool


# Take a connection with `async with pool.connection() as conn:`; it commits when the block ends
# without an error and rolls back otherwise.
PoolDep = Annotated[AsyncConnectionPool, Depends(get_pool)]
