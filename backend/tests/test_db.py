from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

import pytest
from psycopg import AsyncConnection, errors
from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, UserPromptPart

from bean_ai_backend.apps import service as app_requests
from bean_ai_backend.conversations import service as store
from bean_ai_backend.db.migrate import MIGRATIONS_DIR, migrate
from bean_ai_backend.pull_requests import service as pull_requests
from bean_ai_backend.users import service as users
from bean_ai_backend.users.service import User

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def conn(database_url: str) -> AsyncIterator[AsyncConnection]:
    # autocommit: each statement stands alone, so a refused one doesn't poison the next.
    async with await AsyncConnection.connect(database_url, autocommit=True) as c:
        yield c


@pytest.fixture
async def alice(conn: AsyncConnection) -> User:
    return await users.upsert_from_identity(conn, "alice-sub", "alice@example.com")


# Migrations


async def test_migrating_again_is_a_no_op(
    database_url: str, conn: AsyncConnection
) -> None:
    # The template was migrated by the fixture; the app's lifespan migrates again on every start.
    assert await migrate(database_url) == []
    cur = await conn.execute("select name from schema_migrations order by name")
    assert [r[0] for r in await cur.fetchall()] == sorted(
        p.name for p in MIGRATIONS_DIR.glob("*.sql")
    )


async def test_a_failing_migration_leaves_nothing_behind(
    database_url: str, conn: AsyncConnection, tmp_path: Path
) -> None:
    (tmp_path / "0001_ok.sql").write_text("create table ok_table (id int);")
    (tmp_path / "0002_bad.sql").write_text(
        "create table half_done (id int); select * from no_such_table;"
    )
    with pytest.raises(errors.UndefinedTable):
        await migrate(database_url, tmp_path)

    cur = await conn.execute(
        "select to_regclass('ok_table') is not null, to_regclass('half_done') is not null"
    )
    # 0001 committed on its own; 0002 rolled back entirely, and isn't recorded.
    assert await cur.fetchone() == (True, False)
    cur = await conn.execute(
        "select name from schema_migrations where name in (%s, %s)",
        ("0001_ok.sql", "0002_bad.sql"),
    )
    assert [r[0] for r in await cur.fetchall()] == ["0001_ok.sql"]
    # The advisory lock went with the failed transaction: the next run gets it at once.
    (tmp_path / "0002_bad.sql").write_text("create table half_done (id int);")
    assert await migrate(database_url, tmp_path) == ["0002_bad.sql"]


# Users


async def test_upsert_keeps_one_row_per_sub(conn: AsyncConnection, alice: User) -> None:
    again = await users.upsert_from_identity(conn, "alice-sub", "alice@new.example")
    assert again.id == alice.id
    assert again.email == "alice@new.example"


async def test_forgejo_username_is_unique_ignoring_case(
    conn: AsyncConnection, alice: User
) -> None:
    bob = await users.upsert_from_identity(conn, "bob-sub", "bob@example.com")
    await users.set_forgejo_username(conn, alice.id, "Alice")
    with pytest.raises(errors.UniqueViolation):
        await users.set_forgejo_username(conn, bob.id, "alice")
    with pytest.raises(errors.CheckViolation):
        await users.set_forgejo_username(conn, bob.id, "bob smith")
    with pytest.raises(users.UserNotFound):
        await users.set_forgejo_username(conn, uuid4(), "nobody")
    again = await users.upsert_from_identity(conn, "alice-sub", "alice@example.com")
    assert again.forgejo_username == "Alice"


# Conversations


async def test_history_round_trips_through_jsonb(
    conn: AsyncConnection, alice: User
) -> None:
    conv = await store.create(conn, alice.id, "  what   is\nup " + "x" * 80)
    assert conv.title == "what is up " + "x" * 46 + "…"
    history = [
        ModelRequest(parts=[UserPromptPart(content="what is up")]),
        ModelResponse(parts=[TextPart(content="not much")], model_name="m"),
    ]
    await store.record_turn(
        conn, alice.id, conv.id, "what is up", "not much", history, "m"
    )

    loaded = await store.require(conn, alice.id, conv.id)
    assert loaded.history == history
    assert [(m.role, m.content, m.model) for m in loaded.messages] == [
        ("user", "what is up", None),
        ("assistant", "not much", "m"),
    ]


async def test_record_turn_on_a_deleted_conversation_raises(
    conn: AsyncConnection, alice: User
) -> None:
    conv = await store.create(conn, alice.id, "hi")
    assert await store.delete(conn, alice.id, conv.id)
    with pytest.raises(store.ConversationNotFound):
        await store.record_turn(conn, alice.id, conv.id, "hi", "yo", [], "m")


async def test_messages_need_a_model_only_when_assistant(
    conn: AsyncConnection, alice: User
) -> None:
    conv = await store.create(conn, alice.id, "hi")
    for role, model in [("assistant", None), ("user", "m"), ("system", None)]:
        with pytest.raises(errors.CheckViolation):
            await conn.execute(
                "insert into messages (conversation_id, position, role, content, model)"
                " values (%s, 0, %s, 'x', %s)",
                (conv.id, role, model),
            )


# App requests and agent PRs


async def test_app_request_lifecycle(conn: AsyncConnection, alice: User) -> None:
    req = await app_requests.record_opening(
        conn,
        user_id=alice.id,
        name="coffee",
        template="template-static",
        description="beans",
    )
    assert (req.status, req.catalog_pr_number) == ("opening", None)

    opened = await app_requests.mark_open(
        conn, req.id, pr_number=7, pr_url="https://git.example/apps/catalog/pulls/7"
    )
    assert (opened.status, opened.catalog_pr_number) == ("open", 7)
    with pytest.raises(app_requests.NotOpening):
        await app_requests.mark_failed(conn, req.id, error="too late")

    # The name is taken while the request is live...
    with pytest.raises(app_requests.AppNameTaken):
        await app_requests.record_opening(
            conn,
            user_id=alice.id,
            name="coffee",
            template="template-static",
            description="",
        )
    assert [r.id for r in await app_requests.list_for_user(conn, alice.id)] == [req.id]


async def test_a_failed_app_request_frees_its_name(
    conn: AsyncConnection, alice: User
) -> None:
    req = await app_requests.record_opening(
        conn, user_id=alice.id, name="tea", template="template-dynamic", description=""
    )
    failed = await app_requests.mark_failed(conn, req.id, error="Forgejo said 500")
    assert (failed.status, failed.error) == ("failed", "Forgejo said 500")
    again = await app_requests.record_opening(
        conn, user_id=alice.id, name="tea", template="template-tanstack", description=""
    )
    assert again.status == "opening"


@pytest.mark.parametrize(
    ("name", "template"),
    [
        ("Coffee", "template-static"),
        ("-coffee", "template-static"),
        ("coffee-", "template-static"),
        ("a" * 31, "template-static"),
        ("coffee", "template-rails"),
    ],
)
async def test_app_request_names_and_templates_are_checked(
    conn: AsyncConnection, alice: User, name: str, template: str
) -> None:
    with pytest.raises(errors.CheckViolation):
        await app_requests.record_opening(
            conn,
            user_id=alice.id,
            name=name,
            template=template,
            description="",  # type: ignore[arg-type]
        )


async def test_app_requests_and_prs_need_a_real_user(conn: AsyncConnection) -> None:
    with pytest.raises(errors.ForeignKeyViolation):
        await app_requests.record_opening(
            conn,
            user_id=uuid4(),
            name="ghost",
            template="template-static",
            description="",
        )
    with pytest.raises(errors.ForeignKeyViolation):
        await pull_requests.record_opening(
            conn, user_id=uuid4(), repo_owner="apps", repo_name="ghost", head_branch="b"
        )


async def test_pull_request_lifecycle(conn: AsyncConnection, alice: User) -> None:
    req = await app_requests.record_opening(
        conn,
        user_id=alice.id,
        name="coffee",
        template="template-static",
        description="",
    )
    pr = await pull_requests.record_opening(
        conn,
        user_id=alice.id,
        app_request_id=req.id,
        repo_owner="apps",
        repo_name="coffee",
        head_branch="bean/add-menu",
    )
    assert (pr.status, pr.base_branch, pr.pr_number) == ("opening", "main", None)
    opened = await pull_requests.mark_open(
        conn, pr.id, pr_number=3, pr_url="https://git.example/apps/coffee/pulls/3"
    )
    assert (opened.status, opened.pr_number) == ("open", 3)
    with pytest.raises(pull_requests.NotOpening):
        await pull_requests.mark_open(conn, pr.id, pr_number=4, pr_url="u")

    # The same PR number can't be recorded twice for one repo.
    other = await pull_requests.record_opening(
        conn,
        user_id=alice.id,
        repo_owner="apps",
        repo_name="coffee",
        head_branch="bean/x",
    )
    with pytest.raises(errors.UniqueViolation):
        await pull_requests.mark_open(conn, other.id, pr_number=3, pr_url="u")
    failed = await pull_requests.mark_failed(conn, other.id, error="branch missing")
    assert failed.status == "failed"
    assert {p.id for p in await pull_requests.list_for_user(conn, alice.id)} == {
        pr.id,
        other.id,
    }


async def test_status_and_pr_fields_must_agree(
    conn: AsyncConnection, alice: User
) -> None:
    # 'open' without a number, and 'failed' without an error, are refused by the table itself.
    for status, number, error in [
        ("open", None, None),
        ("failed", None, None),
        ("opening", 1, None),
    ]:
        with pytest.raises(errors.CheckViolation):
            await conn.execute(
                "insert into agent_pull_requests (user_id, repo_owner, repo_name, head_branch,"
                " status, pr_number, pr_url, error) values (%s, 'apps', 'r', 'b', %s, %s, %s, %s)",
                (alice.id, status, number, "u" if number else None, error),
            )
