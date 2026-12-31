import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import httpx
import psycopg
import pytest
from conftest import BOB
from fastapi.testclient import TestClient
from psycopg import errors
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from vllm_fake import FakeSwitcher, vllm_running

from bean_ai_backend.agents.factory import get_agent
from bean_ai_backend.core.config import agents, settings
from bean_ai_backend.core.connections import Connections
from bean_ai_backend.core.database import Sessions, make_sessions, open_engine
from bean_ai_backend.models.gpu_lock import GpuLock
from bean_ai_backend.models.user import User
from bean_ai_backend.services import users as user_service
from bean_ai_backend.services.chat.model_lock import (
    ModelInUse,
    ModelUnavailable,
    claim,
    get_or_lock_model,
    locked_gpu_row,
    switch_model,
)

LOCAL = "qwen3-14b-abliterated"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def sessions(database_url: str) -> AsyncIterator[Sessions]:
    async with open_engine(database_url) as engine:
        yield make_sessions(engine)


@pytest.fixture
async def people(sessions: Sessions) -> tuple[User, User]:
    async with sessions.begin() as s:
        return (
            await user_service.upsert_from_identity(
                s, "alice-sub", "alice@example.com"
            ),
            await user_service.upsert_from_identity(s, "bob-sub", "bob@example.com"),
        )


async def try_claim(sessions: Sessions, user: User, model: str) -> bool:
    return await claim(sessions, user.id, model)


async def current(sessions: Sessions) -> GpuLock:
    async with sessions() as s:
        return await s.get_one(GpuLock, True)


async def go_idle(sessions: Sessions, minutes: int) -> None:
    async with sessions.begin() as s:
        await s.execute(
            text(
                "update gpu_lock set last_activity_at = now() - make_interval(mins => :m)"
            ),
            {"m": minutes},
        )


@pytest.mark.anyio
async def test_a_free_lock_is_claimed_and_the_holder_can_switch(
    sessions, people
) -> None:
    alice, _ = people
    assert await try_claim(sessions, alice, "coder")
    assert await try_claim(sessions, alice, "law")
    assert await try_claim(sessions, alice, "law") is False  # already loaded
    lock = await current(sessions)
    assert (lock.holder_id, lock.model_id) == (alice.id, "law")


@pytest.mark.anyio
async def test_a_guest_can_use_the_model_but_not_change_it_or_renew_the_lock(
    sessions, people
) -> None:
    alice, bob = people
    await try_claim(sessions, alice, "coder")
    await go_idle(sessions, 10)
    before = await current(sessions)
    assert await try_claim(sessions, bob, "coder") is False
    with pytest.raises(ModelInUse, match="alice@example.com is using the GPUs"):
        await try_claim(sessions, bob, "law")
    after = await current(sessions)
    assert (after.holder_id, after.model_id) == (alice.id, "coder")
    assert after.last_activity_at == before.last_activity_at


@pytest.mark.anyio
async def test_it_frees_itself_after_30_idle_minutes(sessions, people) -> None:
    alice, bob = people
    await try_claim(sessions, alice, "coder")
    await go_idle(sessions, 29)
    with pytest.raises(ModelInUse):
        await try_claim(sessions, bob, "law")
    await go_idle(sessions, 31)
    assert await try_claim(sessions, bob, "law")
    assert (await current(sessions)).holder_id == bob.id


@pytest.mark.anyio
async def test_a_new_holder_of_the_same_model_doesnt_load_it_again(
    sessions, people
) -> None:
    alice, bob = people
    await try_claim(sessions, alice, "coder")
    await go_idle(sessions, 31)
    assert await try_claim(sessions, bob, "coder") is False
    assert (await current(sessions)).holder_id == bob.id


@pytest.mark.anyio
async def test_two_claims_at_once_have_one_winner(sessions, people) -> None:
    alice, bob = people
    async with locked_gpu_row(sessions) as lock:
        second = asyncio.create_task(try_claim(sessions, bob, "law"))
        await asyncio.sleep(0.3)
        assert not second.done()  # waiting for the row
        lock.holder_id = alice.id
        lock.model_id = "coder"
        lock.last_activity_at = datetime.now(UTC)
    with pytest.raises(ModelInUse):
        await second
    assert (await current(sessions)).holder_id == alice.id


@pytest.mark.anyio
async def test_there_is_never_a_second_row(sessions, people) -> None:
    for value, error in [
        ("true", errors.UniqueViolation),
        ("false", errors.CheckViolation),
    ]:
        with pytest.raises(IntegrityError) as e:
            async with sessions.begin() as s:
                await s.execute(text(f"insert into gpu_lock (id) values ({value})"))
        assert isinstance(e.value.orig, error)


@pytest.mark.anyio
async def test_deleting_the_holder_frees_it(sessions, people) -> None:
    alice, bob = people
    await try_claim(sessions, alice, "coder")
    async with sessions.begin() as s:
        await s.execute(text("delete from users where id = :id"), {"id": alice.id})
    assert await try_claim(sessions, bob, "law")


def test_a_refused_chat_is_a_409_and_saves_nothing(
    client: TestClient, database_url: str
) -> None:
    with psycopg.connect(database_url) as c:
        c.execute(
            "with bob as (insert into users (zitadel_sub, email)"
            " values ('bob-sub', 'bob@example.com') returning id)"
            " update gpu_lock set holder_id = bob.id, model_id = 'other',"
            " last_activity_at = now() from bob"
        )
    client.app.state.connections = Connections(
        forgejo=None, vllm=vllm_running(LOCAL), storage=None
    )
    res = client.post("/api/chat", json={"message": "hi", "model": LOCAL})
    assert res.status_code == 409
    assert "bob@example.com is using the GPUs with other" in res.json()["detail"]
    with psycopg.connect(database_url) as c:
        assert c.execute("select count(*) from conversations").fetchone() == (0,)


@pytest.mark.anyio
async def test_vllm_is_only_asked_when_the_model_changes(sessions, people) -> None:
    alice, bob = people
    await get_or_lock_model(sessions, vllm_running(LOCAL), alice.id, LOCAL)
    # This vLLM fails every request, so these pass only if nothing is sent to it.
    await get_or_lock_model(sessions, vllm_running(None), alice.id, LOCAL)
    await get_or_lock_model(sessions, vllm_running(None), bob.id, LOCAL)
    assert (await current(sessions)).holder_id == alice.id


@pytest.mark.anyio
@pytest.mark.parametrize("running", ["another-model", None])
async def test_a_model_that_wont_load_is_forgotten_and_retried(
    sessions, people, running
) -> None:
    alice, _ = people
    for _ in range(2):  # the second try must ask vLLM again, not trust the row
        with pytest.raises(ModelUnavailable, match="isn't running"):
            await get_or_lock_model(sessions, vllm_running(running), alice.id, LOCAL)
        lock = await current(sessions)
        assert (lock.holder_id, lock.model_id) == (None, None)


@pytest.mark.anyio
async def test_cloud_models_never_touch_the_lock(sessions, people) -> None:
    alice, _ = people
    assert await get_or_lock_model(sessions, None, alice.id, "claude-sonnet-5")
    assert (await current(sessions)).holder_id is None


def test_no_vllm_is_a_503_and_saves_nothing(
    client: TestClient, database_url: str
) -> None:
    res = client.post("/api/chat", json={"message": "hi", "model": LOCAL})
    assert res.status_code == 503
    with psycopg.connect(database_url) as c:
        assert c.execute("select count(*) from conversations").fetchone() == (0,)
        assert c.execute("select holder_id from gpu_lock").fetchone() == (None,)


def test_a_404_from_vllm_mid_chat_clears_the_row(
    client: TestClient, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def gone(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        raise ModelHTTPError(404, LOCAL, "The model does not exist.")
        yield ""

    monkeypatch.setattr(settings, "vllm_url", "http://vllm.test")
    client.app.state.connections = Connections(
        forgejo=None, vllm=vllm_running(LOCAL), storage=None
    )
    with get_agent(agents.default, LOCAL).override(
        model=FunctionModel(stream_function=gone)
    ):
        res = client.post("/api/chat", json={"message": "hi", "model": LOCAL})
    assert "isn't running right now" in res.text
    with psycopg.connect(database_url) as c:
        row = c.execute("select holder_id, model_id from gpu_lock").fetchone()
    assert row == (None, None)


def test_take_see_and_release_the_lock(client: TestClient, database_url: str) -> None:
    client.app.state.connections = Connections(
        forgejo=None, vllm=vllm_running(LOCAL), storage=None
    )
    free = {
        "online": True,
        "model_id": LOCAL,
        "holder": None,
        "seconds_left": None,
        "switching": None,
        "switchable": [],
    }
    assert client.get("/api/gpu-lock").json() == free

    mine = client.post("/api/gpu-lock").json()
    assert mine["holder"] == {"name": "alice@example.com", "is_you": True}
    assert 1795 <= mine["seconds_left"] <= 1800

    # Bob sees who has it, can't take it, and can't release it for her.
    seen = client.get("/api/gpu-lock", headers=BOB).json()
    assert seen["holder"] == {"name": "alice@example.com", "is_you": False}
    refused = client.post("/api/gpu-lock", headers=BOB)
    assert refused.status_code == 409
    assert "alice@example.com has the GPUs" in refused.json()["detail"]
    assert client.delete("/api/gpu-lock", headers=BOB).json()["holder"] is not None

    # Once she is idle for 30 minutes it reads as free.
    with psycopg.connect(database_url) as c:
        c.execute("update gpu_lock set last_activity_at = now() - interval '30 min'")
    assert client.get("/api/gpu-lock").json() == free
    assert client.post("/api/gpu-lock", headers=BOB).json()["holder"]["is_you"]
    assert client.delete("/api/gpu-lock", headers=BOB).json() == free


def test_there_is_no_lock_to_take_when_vllm_is_down(client: TestClient) -> None:
    client.app.state.connections = Connections(
        forgejo=None, vllm=vllm_running(None), storage=None
    )
    assert client.get("/api/gpu-lock").json()["online"] is False
    assert client.post("/api/gpu-lock").status_code == 503


CODER = "qwen3-coder-30b"


def test_switching_models(client: TestClient) -> None:
    gpus = FakeSwitcher(LOCAL, CODER)
    client.app.state.connections = Connections(
        forgejo=None, vllm=gpus.client(), storage=None
    )

    def switch(model: str, headers: dict[str, str] | None = None) -> httpx.Response:
        body = {"model_id": model}
        return client.post("/api/gpu-lock/switch", json=body, headers=headers)

    def chat(model: str) -> httpx.Response:
        return client.post("/api/chat", json={"message": "hi", "model": model})

    # A model that isn't loaded is refused, and asking for it doesn't switch.
    assert "isn't loaded" in chat(CODER).json()["detail"]
    assert client.get("/api/gpu-lock").json()["holder"] is None

    # Switching takes the lock. Until it's done, both local models are refused.
    res = switch(CODER)
    assert res.status_code == 202
    assert res.json()["holder"]["is_you"]
    assert res.json()["switching"] == {"model_id": CODER, "seconds_left": 70}
    for model in (LOCAL, CODER):
        refused = chat(model)
        assert refused.status_code == 503
        assert "loading Qwen3 Coder" in refused.json()["detail"]
    assert switch(LOCAL).status_code == 503

    # Slower than the estimate: the countdown stops at zero.
    gpus.seconds = 500
    assert client.get("/api/gpu-lock").json()["switching"]["seconds_left"] == 0

    gpus.finish(CODER)
    done = client.get("/api/gpu-lock").json()
    assert (done["model_id"], done["switching"]) == (CODER, None)
    assert switch(LOCAL, BOB).status_code == 409
    assert gpus.loading is None


def test_only_known_models_can_be_switched_to(client: TestClient) -> None:
    client.app.state.connections = Connections(
        forgejo=None, vllm=FakeSwitcher(LOCAL).client(), storage=None
    )
    for model in (CODER, "claude-sonnet-5", "nonsense"):
        res = client.post("/api/gpu-lock/switch", json={"model_id": model})
        assert res.status_code == 503
        assert "can't switch to" in res.json()["detail"]
    assert client.get("/api/gpu-lock").json()["holder"] is None


@pytest.mark.anyio
async def test_a_switch_that_went_back_leaves_the_old_model_usable(
    sessions, people
) -> None:
    alice, bob = people
    gpus = FakeSwitcher(LOCAL, CODER)
    async with gpus.client() as vllm:
        await switch_model(sessions, vllm, alice.id, CODER)
        assert (await current(sessions)).model_id == CODER
        gpus.finish(LOCAL)
        # Bob is a guest; the row still says coder until someone chats.
        assert await get_or_lock_model(sessions, vllm, bob.id, LOCAL) == LOCAL
    lock = await current(sessions)
    assert (lock.holder_id, lock.model_id) == (alice.id, LOCAL)
