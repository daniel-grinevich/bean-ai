from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, Request
from psycopg_pool import AsyncConnectionPool

TIMEOUT_SECONDS = 10.0


@asynccontextmanager
async def open_pool(database_url: str) -> AsyncIterator[AsyncConnectionPool]:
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


PoolDep = Annotated[AsyncConnectionPool, Depends(get_pool)]
