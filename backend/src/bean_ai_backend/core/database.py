from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Any, ClassVar
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy import DateTime, MetaData, Text, Uuid, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from .constants import (
    CONNECT_TIMEOUT_SECONDS,
    NAMING_CONVENTION,
    POOL_SIZE,
    POOL_TIMEOUT_SECONDS,
)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        str: Text(),
        datetime: DateTime(timezone=True),
        UUID: Uuid(),
    }


Sessions = async_sessionmaker[AsyncSession]


def engine_url(database_url: str) -> URL:
    try:
        url = make_url(database_url)
    except ArgumentError as e:
        raise RuntimeError(
            "DATABASE_URL must be a URL like postgresql://user:password@host:5432/dbname"
        ) from e
    return url.set(drivername="postgresql+psycopg")


@asynccontextmanager
async def open_engine(database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(
        engine_url(database_url),
        pool_size=POOL_SIZE,
        max_overflow=0,
        pool_timeout=POOL_TIMEOUT_SECONDS,
        pool_pre_ping=True,
        # Errors would print the values, and with them what people wrote, into the logs.
        hide_parameters=True,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    )
    try:
        # Fails closed: an unreachable database stops the server from starting.
        async with engine.connect() as conn:
            await conn.execute(text("select 1"))
        yield engine
    finally:
        await engine.dispose()


def make_sessions(engine: AsyncEngine) -> Sessions:
    # Services return rows after their session has closed, so don't expire them on commit.
    return async_sessionmaker(engine, expire_on_commit=False)


def get_sessions(request: Request) -> Sessions:
    return request.app.state.sessions


# A unit of work is `async with sessions.begin() as session:`: it commits when the block ends and
# rolls back on an error. Never hold one across an agent run; take one before and one after.
SessionsDep = Annotated[Sessions, Depends(get_sessions)]
