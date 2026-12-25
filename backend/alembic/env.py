import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection

from bean_ai_backend import models  # noqa: F401  registers every table on Base.metadata
from bean_ai_backend.core.config import settings
from bean_ai_backend.core.database import Base, open_engine
from bean_ai_backend.core.migrate import take_migration_lock


def run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_from_cli() -> None:
    if not settings.database_url:
        raise SystemExit("DATABASE_URL is not set")
    async with open_engine(settings.database_url) as engine, engine.begin() as conn:
        await take_migration_lock(conn)
        await conn.run_sync(run_migrations)


if context.is_offline_mode():
    raise SystemExit("Offline (--sql) migrations aren't supported")

# bean's migrate() passes its own locked connection; the alembic CLI doesn't.
connection = context.config.attributes.get("connection")
if connection is None:
    if context.config.config_file_name is not None:
        fileConfig(context.config.config_file_name, disable_existing_loggers=False)
    asyncio.run(run_from_cli())
else:
    run_migrations(connection)
