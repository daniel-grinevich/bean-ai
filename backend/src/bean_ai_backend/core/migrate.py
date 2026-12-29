import asyncio
import logging
import sys
from dataclasses import dataclass
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Connection, inspect, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from .config import settings
from .constants import (
    ALEMBIC_INI,
    ALEMBIC_VERSION_TABLE,
    MIGRATION_LOCK_KEY,
    MIGRATION_LOCK_TIMEOUT,
)
from .database import open_engine

logger = logging.getLogger("bean")


class SchemaMismatch(RuntimeError):
    """The database isn't one bean can migrate safely. Nothing was changed."""


@dataclass(frozen=True)
class MigrationOutcome:
    before: str | None
    after: str | None


def _upgrade(conn: Connection, config: Config, target: str) -> MigrationOutcome:
    config.attributes["connection"] = conn
    tables = set(inspect(conn).get_table_names())
    if tables and ALEMBIC_VERSION_TABLE not in tables:
        raise SchemaMismatch(
            f"The database has tables ({', '.join(sorted(tables))}) but no "
            f"{ALEMBIC_VERSION_TABLE}, so bean can't tell which schema it has. "
            "Nothing was changed."
        )
    before = MigrationContext.configure(conn).get_current_revision()
    command.upgrade(config, target)
    after = MigrationContext.configure(conn).get_current_revision()
    return MigrationOutcome(before=before, after=after)


def alembic_config(alembic_ini: Path = ALEMBIC_INI) -> Config:
    if not alembic_ini.is_file():
        raise FileNotFoundError(
            f"{alembic_ini} not found in {Path.cwd()}: run bean from backend/ (/app in the image)"
        )
    return Config(str(alembic_ini))


async def take_migration_lock(conn: AsyncConnection) -> None:
    # Held until the transaction ends, on success and on failure alike.
    await conn.execute(text(f"set local lock_timeout = '{MIGRATION_LOCK_TIMEOUT}'"))
    await conn.execute(
        text("select pg_advisory_xact_lock(:key)"), {"key": MIGRATION_LOCK_KEY}
    )


async def migrate(
    engine: AsyncEngine, target: str = "head", alembic_ini: Path = ALEMBIC_INI
) -> MigrationOutcome:
    """Upgrade the database to `target`; an empty one is built from scratch.

    Everything runs in one transaction under the advisory lock, so a failure leaves the database as
    it was and stops the server from starting.
    """
    config = alembic_config(alembic_ini)
    async with engine.begin() as conn:
        await take_migration_lock(conn)
        outcome = await conn.run_sync(_upgrade, config, target)
    if outcome.after != outcome.before:
        logger.warning(
            "Database schema upgraded from %s to %s", outcome.before, outcome.after
        )
    else:
        logger.info("Database schema is up to date at %s", outcome.after)
    return outcome


async def _main() -> None:
    async with open_engine(settings.database_url) as engine:
        await migrate(engine)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if not settings.database_url:
        sys.exit("DATABASE_URL is not set")
    asyncio.run(_main())
