import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.script import ScriptDirectory
from psycopg import sql
from schema_snapshot import (
    Snapshot,
    current_schema_oid,
    describe_differences,
    schema_snapshot,
)
from sqlalchemy import URL, Connection
from sqlalchemy.exc import OperationalError, ProgrammingError

from bean_ai_backend import models  # noqa: F401  registers every table on Base.metadata
from bean_ai_backend.core.constants import MIGRATION_LOCK_KEY
from bean_ai_backend.core.database import Base, open_engine
from bean_ai_backend.core.migrate import (
    MigrationOutcome,
    SchemaMismatch,
    alembic_config,
    migrate,
)

pytestmark = pytest.mark.anyio

BACKEND = Path(__file__).parents[1]
HEAD = ScriptDirectory.from_config(alembic_config()).get_current_head()
TABLES = [
    "users",
    "conversations",
    "messages",
    "app_requests",
    "agent_pull_requests",
    "gpu_lock",
    "artifacts",
    "user_artifacts",
    "message_artifacts",
    "personal_memories",
    "message_chunks",
    "agent_memories",
    "groups",
    "group_members",
    "connections",
    "user_grants",
    "group_grants",
    "access_changes",
    "tool_results",
    "chat_notes",
    "chat_summaries",
    "memory_ends",
    "memory_replacements",
    "memory_tidy_marks",
]
ROWS = """
insert into users (id, zitadel_sub, email, forgejo_username) values
  ('00000000-0000-0000-0000-00000000a11c', 'alice-sub', 'alice@example.com', 'alice');
insert into conversations (id, user_id, title, model_history) values
  ('00000000-0000-0000-0000-0000000000c1', '00000000-0000-0000-0000-00000000a11c', 'hi',
   '[{"kind": "request", "parts": []}]');
insert into messages (conversation_id, position, role, content, model) values
  ('00000000-0000-0000-0000-0000000000c1', 0, 'user', 'hi', null),
  ('00000000-0000-0000-0000-0000000000c1', 1, 'assistant', 'yo', 'm');
insert into app_requests (id, user_id, conversation_id, name, template, description, status,
                          catalog_pr_number, catalog_pr_url) values
  ('00000000-0000-0000-0000-0000000000a1', '00000000-0000-0000-0000-00000000a11c',
   '00000000-0000-0000-0000-0000000000c1', 'coffee', 'template-static', 'beans', 'open', 7, 'u');
insert into agent_pull_requests (user_id, app_request_id, repo_owner, repo_name, head_branch,
                                 status, error) values
  ('00000000-0000-0000-0000-00000000a11c', '00000000-0000-0000-0000-0000000000a1', 'apps',
   'coffee', 'bean/menu', 'failed', 'branch missing');
insert into artifacts (id, kind, storage_key, filename, content_type, size) values
  ('00000000-0000-0000-0000-0000000000f1', 'upload', 'a/1', 'menu.pdf', 'application/pdf', 9);
insert into user_artifacts (artifact_id, user_id) values
  ('00000000-0000-0000-0000-0000000000f1', '00000000-0000-0000-0000-00000000a11c');
insert into message_artifacts (message_id, artifact_id)
  select id, '00000000-0000-0000-0000-0000000000f1' from messages where role = 'user';
insert into personal_memories (user_id, content) values
  ('00000000-0000-0000-0000-00000000a11c', 'Likes tea.');
insert into agent_memories (user_id, content) values
  ('00000000-0000-0000-0000-00000000a11c', 'Tests run with pytest.');
insert into connections (name, kind, type, auth) values ('forgejo', 'tools', 'openapi', 'per_user');
insert into user_grants (user_id, connection_id, level)
  select '00000000-0000-0000-0000-00000000a11c', id, 'use' from connections;
insert into tool_results (conversation_id, number, tool, content, size) values
  ('00000000-0000-0000-0000-0000000000c1', 1, 'list_files', 'a.py', 4);
insert into chat_notes (conversation_id, content) values
  ('00000000-0000-0000-0000-0000000000c1', 'Goal: coffee.');
insert into chat_summaries (conversation_id, first_position, last_position, content, headline) values
  ('00000000-0000-0000-0000-0000000000c1', 0, 1, 'They said hi.', 'Greetings');
insert into personal_memories (id, user_id, content, status) values
  ('00000000-0000-0000-0000-0000000000e1', '00000000-0000-0000-0000-00000000a11c', 'Is vegan.', 'kept'),
  ('00000000-0000-0000-0000-0000000000e2', '00000000-0000-0000-0000-00000000a11c', 'Is vegan.', 'replaced');
insert into memory_replacements (old_id, new_id, reason) values
  ('00000000-0000-0000-0000-0000000000e2', '00000000-0000-0000-0000-0000000000e1', 'same');
insert into memory_ends (memory_id, ends_on) values
  ('00000000-0000-0000-0000-0000000000e1', '2027-01-08');
insert into memory_tidy_marks (memory_id, mark) values
  ('00000000-0000-0000-0000-0000000000e1', 'checked');
"""


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def new_database(postgresql_proc) -> Iterator[Callable[[], str]]:
    """Makes empty databases on the test server, dropped after the test."""
    admin = URL.create(
        "postgresql",
        username=postgresql_proc.user,
        password=postgresql_proc.password or None,
        host=postgresql_proc.host,
        port=postgresql_proc.port,
        database="postgres",
    )
    names: list[str] = []

    def make() -> str:
        name = f"bean_{uuid4().hex[:12]}"
        with psycopg.connect(admin.render_as_string(False), autocommit=True) as c:
            c.execute(sql.SQL("create database {}").format(sql.Identifier(name)))
        names.append(name)
        return admin.set(database=name).render_as_string(hide_password=False)

    yield make
    with psycopg.connect(admin.render_as_string(False), autocommit=True) as c:
        for name in names:
            c.execute(
                sql.SQL("drop database if exists {} with (force)").format(
                    sql.Identifier(name)
                )
            )


def query(url: str, statement: str) -> list[tuple]:
    with psycopg.connect(url) as c:
        return c.execute(statement.encode()).fetchall()


def all_rows(url: str) -> dict[str, list[tuple]]:
    return {t: query(url, f"select * from {t} order by 1") for t in TABLES}


def table_names(url: str) -> set[str]:
    rows = query(url, "select tablename from pg_tables where schemaname = 'public'")
    return {r[0] for r in rows}


async def snapshot(url: str) -> Snapshot:
    async with open_engine(url) as engine, engine.connect() as conn:
        return await conn.run_sync(lambda c: schema_snapshot(c, current_schema_oid(c)))


async def run_migrate(url: str, **kwargs) -> MigrationOutcome:
    async with open_engine(url) as engine:
        return await migrate(engine, **kwargs)


async def alembic_check(url: str) -> None:
    """`alembic check`: raises if autogenerate finds any difference from the models."""

    def check(conn: Connection) -> None:
        config = alembic_config()
        config.attributes["connection"] = conn
        command.check(config)

    async with open_engine(url) as engine, engine.connect() as conn:
        await conn.run_sync(check)


# The same schema two ways


async def test_the_models_are_exactly_the_migrations(new_database) -> None:
    migrated, created = new_database(), new_database()
    await run_migrate(migrated)
    async with open_engine(created) as engine, engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    assert describe_differences(await snapshot(created), await snapshot(migrated)) == []
    await alembic_check(migrated)


# Starting up


async def test_a_fresh_database_is_built_from_scratch(new_database) -> None:
    url = new_database()
    assert await run_migrate(url) == MigrationOutcome(before=None, after=HEAD)
    assert table_names(url) == {*TABLES, "alembic_version"}


async def test_a_second_start_does_nothing(new_database) -> None:
    url = new_database()
    await run_migrate(url)
    query_exec(url, ROWS)
    schema, rows = await snapshot(url), all_rows(url)
    assert await run_migrate(url) == MigrationOutcome(before=HEAD, after=HEAD)
    assert await snapshot(url) == schema
    assert all_rows(url) == rows


def test_two_processes_starting_at_once_migrate_once(new_database) -> None:
    url = new_database()
    env = {**os.environ, "DATABASE_URL": url}
    with psycopg.connect(url) as holder:
        # Hold the lock so both processes are certainly waiting on it at the same time.
        holder.execute("select pg_advisory_xact_lock(%s)", (MIGRATION_LOCK_KEY,))
        procs = [
            subprocess.Popen(
                [sys.executable, "-m", "bean_ai_backend.core.migrate"],
                cwd=BACKEND,
                env=env,
                stderr=subprocess.PIPE,
                text=True,
            )
            for _ in range(2)
        ]
        deadline = time.monotonic() + 20
        waiting = 0
        while waiting < 2 and time.monotonic() < deadline:
            time.sleep(0.1)
            [(waiting,)] = holder.execute(
                "select count(*) from pg_locks where locktype = 'advisory'"
                " and not granted"
            ).fetchall()
        assert waiting == 2
        holder.rollback()
    logs = []
    for proc in procs:
        _, err = proc.communicate(timeout=60)
        assert proc.returncode == 0, err
        logs.append(err)
    assert sum(f"upgraded from None to {HEAD}" in log for log in logs) == 1
    assert sum(f"up to date at {HEAD}" in log for log in logs) == 1
    assert query(url, "select version_num from alembic_version") == [(HEAD,)]


BROKEN_REVISION = f'''
import sqlalchemy as sa
from alembic import op

revision = "0002_broken"
down_revision = "{HEAD}"


def upgrade():
    op.create_table("half_done", sa.Column("id", sa.Integer()))
    op.execute("select * from no_such_table")


def downgrade():
    pass
'''


@pytest.mark.parametrize("existing", [False, True], ids=["fresh", "existing"])
async def test_a_failed_migration_leaves_nothing_behind(
    new_database, tmp_path: Path, existing: bool
) -> None:
    shutil.copy(BACKEND / "alembic.ini", tmp_path)
    shutil.copytree(
        BACKEND / "alembic",
        tmp_path / "alembic",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    (tmp_path / "alembic" / "versions" / "0002_broken.py").write_text(BROKEN_REVISION)
    url = new_database()
    if existing:
        await run_migrate(url)
        query_exec(url, ROWS)
    tables, rows = table_names(url), all_rows(url) if existing else {}

    with pytest.raises(ProgrammingError, match="no_such_table"):
        await run_migrate(url, alembic_ini=tmp_path / "alembic.ini")

    # On a fresh database the baseline went with the broken revision: one transaction.
    assert table_names(url) == tables
    if existing:
        assert all_rows(url) == rows
    # And so did the lock: the next start gets it at once.
    started = time.monotonic()
    assert (await run_migrate(url)).after == HEAD
    assert time.monotonic() - started < 10


# Refusing to start


def query_exec(url: str, statement: str) -> None:
    with psycopg.connect(url, autocommit=True) as c:
        c.execute(statement.encode())


async def test_unknown_tables_are_refused(new_database) -> None:
    url = new_database()
    query_exec(url, "create table users (id integer)")
    with pytest.raises(SchemaMismatch, match="no alembic_version"):
        await run_migrate(url)
    assert table_names(url) == {"users"}


async def test_an_unreachable_database_stops_startup() -> None:
    with pytest.raises(OperationalError):
        async with open_engine("postgresql://bean@127.0.0.1:1/bean"):
            pass
    with pytest.raises(RuntimeError, match="must be a URL"):
        async with open_engine("host=localhost dbname=bean"):
            pass


async def test_the_baseline_cannot_be_downgraded(new_database) -> None:
    url = new_database()
    await run_migrate(url)

    def downgrade(conn: Connection) -> None:
        config = alembic_config()
        config.attributes["connection"] = conn
        command.downgrade(config, "base")

    with pytest.raises(NotImplementedError):
        async with open_engine(url) as engine, engine.begin() as conn:
            await conn.run_sync(downgrade)
    assert table_names(url) == {*TABLES, "alembic_version"}
