from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any
from uuid import uuid4

import pytest
from psycopg import errors
from pydantic_ai.messages import (
    BinaryContent,
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelResponse,
    TextPart,
    UserPromptPart,
)
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from bean_ai_backend.core.database import Sessions, make_sessions, open_engine
from bean_ai_backend.models.user import User
from bean_ai_backend.services import users as user_service
from bean_ai_backend.services.apps import pull_requests as pull_request_service
from bean_ai_backend.services.apps import requests as app_service
from bean_ai_backend.services.chat import conversations as conversation_service

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def sessions(database_url: str) -> AsyncIterator[Sessions]:
    async with open_engine(database_url) as engine:
        yield make_sessions(engine)


@pytest.fixture
def run(sessions: Sessions) -> Callable[..., Awaitable[Any]]:
    """Call one service function in its own unit of work, as the routers and tools do."""

    async def call(fn: Callable[..., Awaitable[Any]], *args: Any, **kwargs: Any) -> Any:
        async with sessions.begin() as session:
            return await fn(session, *args, **kwargs)

    return call


@pytest.fixture
async def alice(run: Callable[..., Awaitable[Any]]) -> User:
    return await run(
        user_service.upsert_from_identity, "alice-sub", "alice@example.com"
    )


def violates(error: type[Exception]) -> Any:
    """pytest.raises for an IntegrityError whose Postgres error is `error`."""
    return pytest.raises(IntegrityError, check=lambda e: isinstance(e.orig, error))


async def execute(sessions: Sessions, sql: str, **params: Any) -> None:
    async with sessions.begin() as session:
        await session.execute(text(sql), params)


# Users


async def test_upsert_keeps_one_row_per_sub(run, alice: User) -> None:
    again = await run(
        user_service.upsert_from_identity, "alice-sub", "alice@new.example"
    )
    assert again.id == alice.id
    assert again.email == "alice@new.example"


async def test_forgejo_username_is_unique_ignoring_case(run, alice: User) -> None:
    bob = await run(user_service.upsert_from_identity, "bob-sub", "bob@example.com")
    await run(user_service.set_forgejo_username, alice.id, "Alice")
    with pytest.raises(user_service.ForgejoUsernameTaken):
        await run(user_service.set_forgejo_username, bob.id, "alice")
    with violates(errors.CheckViolation):
        await run(user_service.set_forgejo_username, bob.id, "bob smith")
    with pytest.raises(user_service.UserNotFound):
        await run(user_service.set_forgejo_username, uuid4(), "nobody")
    again = await run(
        user_service.upsert_from_identity, "alice-sub", "alice@example.com"
    )
    assert again.forgejo_username == "Alice"


# Conversations


async def test_history_round_trips_through_jsonb(run, alice: User) -> None:
    conv = await run(
        conversation_service.create, alice.id, "  what   is\nup " + "x" * 80
    )
    assert conv.title == "what is up " + "x" * 46 + "…"
    assert conv.model_history == []
    history = [
        ModelRequest(
            parts=[
                UserPromptPart(
                    content=[
                        "what is up",
                        BinaryContent(data=b"\x00\xffpng", media_type="image/png"),
                    ]
                )
            ]
        ),
        ModelResponse(parts=[TextPart(content="not much")], model_name="m"),
    ]
    await run(
        conversation_service.record_turn,
        alice.id,
        conv.id,
        "what is up",
        "not much",
        history,
        "m",
    )

    loaded = await run(conversation_service.require, alice.id, conv.id)
    # Exactly what the pre-ORM store loaded: its JSON text through Pydantic AI's adapter.
    assert loaded.model_history == ModelMessagesTypeAdapter.validate_json(
        ModelMessagesTypeAdapter.dump_json(history)
    )
    assert loaded.model_history[0].parts[0].content[1].data == b"\x00\xffpng"
    assert [(m.role, m.content, m.model) for m in loaded.messages] == [
        ("user", "what is up", None),
        ("assistant", "not much", "m"),
    ]
    [item] = await run(conversation_service.list_for_user, alice.id)
    assert (item.id, item.message_count) == (conv.id, 2)


async def test_record_turn_on_a_deleted_conversation_raises(run, alice: User) -> None:
    conv = await run(conversation_service.create, alice.id, "hi")
    assert await run(conversation_service.delete, alice.id, conv.id)
    assert not await run(conversation_service.delete, alice.id, conv.id)
    with pytest.raises(conversation_service.ConversationNotFound):
        await run(
            conversation_service.record_turn, alice.id, conv.id, "hi", "yo", [], "m"
        )


async def test_messages_need_a_model_only_when_assistant(
    run, sessions: Sessions, alice: User
) -> None:
    conv = await run(conversation_service.create, alice.id, "hi")
    for role, model in [("assistant", None), ("user", "m"), ("system", None)]:
        with violates(errors.CheckViolation):
            await execute(
                sessions,
                "insert into messages (conversation_id, position, role, content, model)"
                " values (:conv, 0, :role, 'x', :model)",
                conv=conv.id,
                role=role,
                model=model,
            )


# App requests and agent PRs


async def test_app_request_lifecycle(run, alice: User) -> None:
    req = await run(
        app_service.record_opening,
        user_id=alice.id,
        name="coffee",
        template="template-static",
        description="beans",
    )
    assert (req.status, req.catalog_pr_number) == ("opening", None)

    opened = await run(
        app_service.mark_open,
        req.id,
        pr_number=7,
        pr_url="https://git.example/apps/catalog/pulls/7",
    )
    assert (opened.status, opened.catalog_pr_number) == ("open", 7)
    with pytest.raises(app_service.NotOpening):
        await run(app_service.mark_failed, req.id, error="too late")

    # The name is taken while the request is live...
    with pytest.raises(app_service.AppNameTaken):
        await run(
            app_service.record_opening,
            user_id=alice.id,
            name="coffee",
            template="template-static",
            description="",
        )
    assert [r.id for r in await run(app_service.list_for_user, alice.id)] == [req.id]


async def test_a_failed_app_request_frees_its_name(run, alice: User) -> None:
    req = await run(
        app_service.record_opening,
        user_id=alice.id,
        name="tea",
        template="template-dynamic",
        description="",
    )
    failed = await run(app_service.mark_failed, req.id, error="Forgejo said 500")
    assert (failed.status, failed.error) == ("failed", "Forgejo said 500")
    again = await run(
        app_service.record_opening,
        user_id=alice.id,
        name="tea",
        template="template-tanstack",
        description="",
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
    run, alice: User, name: str, template: str
) -> None:
    with violates(errors.CheckViolation):
        await run(
            app_service.record_opening,
            user_id=alice.id,
            name=name,
            template=template,
            description="",
        )


async def test_app_requests_and_prs_need_a_real_user(run) -> None:
    with violates(errors.ForeignKeyViolation):
        await run(
            app_service.record_opening,
            user_id=uuid4(),
            name="ghost",
            template="template-static",
            description="",
        )
    with violates(errors.ForeignKeyViolation):
        await run(
            pull_request_service.record_opening,
            user_id=uuid4(),
            repo_owner="apps",
            repo_name="ghost",
            head_branch="b",
        )


async def test_pull_request_lifecycle(run, alice: User) -> None:
    req = await run(
        app_service.record_opening,
        user_id=alice.id,
        name="coffee",
        template="template-static",
        description="",
    )
    pr = await run(
        pull_request_service.record_opening,
        user_id=alice.id,
        app_request_id=req.id,
        repo_owner="apps",
        repo_name="coffee",
        head_branch="bean/add-menu",
    )
    assert (pr.status, pr.base_branch, pr.pr_number) == ("opening", "main", None)
    opened = await run(
        pull_request_service.mark_open,
        pr.id,
        pr_number=3,
        pr_url="https://git.example/apps/coffee/pulls/3",
    )
    assert (opened.status, opened.pr_number) == ("open", 3)
    with pytest.raises(pull_request_service.NotOpening):
        await run(pull_request_service.mark_open, pr.id, pr_number=4, pr_url="u")

    # The same PR number can't be recorded twice for one repo.
    other = await run(
        pull_request_service.record_opening,
        user_id=alice.id,
        repo_owner="apps",
        repo_name="coffee",
        head_branch="bean/x",
    )
    with violates(errors.UniqueViolation):
        await run(pull_request_service.mark_open, other.id, pr_number=3, pr_url="u")
    failed = await run(
        pull_request_service.mark_failed, other.id, error="branch missing"
    )
    assert failed.status == "failed"
    assert {p.id for p in await run(pull_request_service.list_for_user, alice.id)} == {
        pr.id,
        other.id,
    }


async def test_status_and_pr_fields_must_agree(sessions: Sessions, alice: User) -> None:
    # 'open' without a number, and 'failed' without an error, are refused by the table itself.
    for status, number, error in [
        ("open", None, None),
        ("failed", None, None),
        ("opening", 1, None),
    ]:
        with violates(errors.CheckViolation):
            await execute(
                sessions,
                "insert into agent_pull_requests (user_id, repo_owner, repo_name, head_branch,"
                " status, pr_number, pr_url, error)"
                " values (:user, 'apps', 'r', 'b', :status, :number, :url, :error)",
                user=alice.id,
                status=status,
                number=number,
                url="u" if number else None,
                error=error,
            )
