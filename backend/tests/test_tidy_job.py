"""The nightly job on a real Temporal dev server, which the SDK downloads the first time."""

import json
import logging
from collections.abc import AsyncIterator
from contextlib import suppress
from uuid import UUID

import psycopg
import pytest
from conftest import compares
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from temporalio.client import (
    Client,
    ScheduleActionStartWorkflow,
    WorkflowFailureError,
    WorkflowHandle,
)
from temporalio.testing import WorkflowEnvironment
from vllm_fake import vllm_running

from bean_ai_backend import worker
from bean_ai_backend.agents.tidier import both_true, second_look, tidier
from bean_ai_backend.core.config import settings
from bean_ai_backend.core.database import make_sessions, open_engine
from bean_ai_backend.lib.temporal import keep_schedule
from bean_ai_backend.services.memory import tidying
from bean_ai_backend.services.memory.constants import TIDY_JOB_ID
from bean_ai_backend.services.memory.tidy_workflow import TidyMemories

pytestmark = pytest.mark.anyio

QUEUE = "test"
SECRET = "The user is secretly vegetarian."


@pytest.fixture(scope="module")
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="module")
async def temporal() -> AsyncIterator[Client]:
    async with await WorkflowEnvironment.start_local() as env:
        yield env.client


@pytest.fixture
def people(database_url: str, monkeypatch: pytest.MonkeyPatch) -> list[UUID]:
    """Two people with two facts each, and one without any."""
    monkeypatch.setattr(settings, "vllm_url", "http://vllm.test")
    with psycopg.connect(database_url) as c:
        ids = [
            row[0]
            for row in c.execute(
                "insert into users (zitadel_sub, email) select n, n || '@example.com'"
                " from unnest(array['a', 'b', 'c']) n returning id"
            )
        ]
        for id in ids[:2]:
            for fact in (SECRET, "The user is vegan."):
                c.execute(
                    "insert into personal_memories (user_id, content, created_at)"
                    " values (%s, %s, clock_timestamp())",
                    (id, fact),
                )
    return sorted(ids[:2])


def vegan(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    merge = {"numbers": [1, 2], "reason": "outdated", "fact": "The user is vegan."}
    return ModelResponse(parts=[TextPart(json.dumps({"merges": [merge]}))])


async def run_job(
    temporal: Client, url: str, running: str | None = "qwen3-coder-30b"
) -> WorkflowHandle[TidyMemories, dict[str, int]]:
    """One night. Returns when it is over, however it ended."""
    # The model first: the worker's tasks see what was set before they started.
    with (
        tidier.override(model=FunctionModel(vegan)),
        second_look.override(model=compares(set())),
        both_true.override(model=compares(set())),
    ):
        return await _run_job(temporal, url, running)


async def _run_job(
    temporal: Client, url: str, running: str | None
) -> WorkflowHandle[TidyMemories, dict[str, int]]:
    async with (
        open_engine(url) as engine,
        worker.make_worker(
            temporal, QUEUE, make_sessions(engine), vllm_running(running)
        ),
    ):
        handle = await temporal.start_workflow(
            TidyMemories.run, id=TIDY_JOB_ID, task_queue=QUEUE
        )
        with suppress(WorkflowFailureError):
            await handle.result()
        return handle


async def stored_by_temporal(handle: WorkflowHandle) -> str:
    return (await handle.fetch_history()).to_json()


def used(url: str) -> list[str]:
    with psycopg.connect(url) as c:
        rows = c.execute("select content from personal_memories where status = 'kept'")
        return [row[0] for row in rows]


async def test_a_night(temporal: Client, database_url: str, people: list[UUID]) -> None:
    handle = await run_job(temporal, database_url)
    assert await handle.result() == {"merged": 2}
    assert used(database_url) == ["The user is vegan."] * 2
    # Temporal knows who, not what.
    history = await stored_by_temporal(handle)
    assert "vegan" not in history and "vegetarian" not in history
    # Nothing changed since, so the next night has nobody to do.
    assert await (await run_job(temporal, database_url)).result() == {}


async def test_a_skipped_night_does_not_look_like_a_success(
    temporal: Client, database_url: str, people: list[UUID]
) -> None:
    handle = await run_job(temporal, database_url, running=None)
    with pytest.raises(WorkflowFailureError) as failed:
        await handle.result()
    assert "no_local_model: 2" in str(failed.value.cause)
    assert len(used(database_url)) == 4


async def test_one_person_failing_does_not_stop_the_others(
    temporal: Client,
    database_url: str,
    people: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    real = tidying.apply
    tries: list[UUID] = []

    async def breaks_for_the_first(session, user_id, seen, merges) -> None:
        if user_id == people[0]:
            tries.append(user_id)
            raise RuntimeError(f"broke on {seen[0].content}")
        await real(session, user_id, seen, merges)

    monkeypatch.setattr(tidying, "apply", breaks_for_the_first)
    handle = await run_job(temporal, database_url)
    with pytest.raises(WorkflowFailureError) as failed:
        await handle.result()
    assert "failed: 1, merged: 1" in str(failed.value.cause)
    assert len(tries) == 3
    assert sorted(used(database_url)) == [
        SECRET,
        "The user is vegan.",
        "The user is vegan.",
    ]
    # The error quoted a fact. Bean's own log has the error, Temporal has neither.
    assert "the activity tidy_person failed" in caplog.text
    history = await stored_by_temporal(handle)
    assert "worker's log says why" in history
    assert "vegetarian" not in history and "broke on" not in history


async def test_the_schedule_is_made_once_and_stays_paused(temporal: Client) -> None:
    await keep_schedule(temporal, TIDY_JOB_ID, worker.nightly_tidying(QUEUE))
    handle = temporal.get_schedule_handle(TIDY_JOB_ID)
    await handle.pause(note="by hand")
    await keep_schedule(temporal, TIDY_JOB_ID, worker.nightly_tidying("other"))
    now = (await handle.describe()).schedule
    assert now.state.paused and now.state.note == "by hand"
    assert isinstance(now.action, ScheduleActionStartWorkflow)
    assert now.action.task_queue == "other"
    await handle.delete()


# Without Temporal


def test_bean_works_without_temporal_and_says_so_once(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING), client:
        assert client.get("/api/memories").status_code == 200
        assert client.get("/api/memories").status_code == 200
    assert caplog.text.count("Background jobs are off") == 1


async def test_a_worker_without_an_address_stops() -> None:
    with pytest.raises(SystemExit, match="TEMPORAL_ADDRESS is not set"):
        await worker.main()
