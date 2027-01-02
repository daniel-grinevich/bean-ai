"""Slow work must not run on the event loop: it would freeze every user's chat.

Each test compares the longest the loop was busy with how long the slow work takes on this same
machine. Only the loop thread's own CPU time counts, so a slow or busy machine can't fail it.
"""

import asyncio
import gc
import io
import json
import tarfile
import time
from asyncio.events import Handle
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from test_api import events
from test_attachments import FakeStorage, ask, storage, upload  # noqa: F401

from bean_ai_backend.agents.factory import get_agent
from bean_ai_backend.core.config import agents, model_registry, settings
from bean_ai_backend.lib.code_repos import forgejo
from bean_ai_backend.lib.forgejo import ForgejoClient
from bean_ai_backend.services.artifacts import text as text_service


def cpu_seconds(work: Callable[[], object]) -> float:
    start = time.thread_time()
    work()
    return time.thread_time() - start


@pytest.fixture
def busy(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[float]]:
    """CPU seconds of every callback an event loop runs."""
    seconds: list[float] = []
    run = Handle._run

    def timed(self: Handle) -> None:
        seconds.append(cpu_seconds(lambda: run(self)))

    monkeypatch.setattr(Handle, "_run", timed)
    # A collection could land in any callback.
    gc.disable()
    yield seconds
    gc.enable()


def test_searching_a_repo(busy: list[float]) -> None:
    source = b"def handler(request): return coffee\n" * 500
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz", compresslevel=1) as tar:
        for n in range(1000):
            entry = tarfile.TarInfo(f"repo/{n}.py")
            entry.size = len(source)
            tar.addfile(entry, io.BytesIO(source))
    archive = packed.getvalue()

    class Client(ForgejoClient):
        async def get_archive(self, *args: object) -> bytes:
            return archive

    client = Client("http://forgejo.test", "token")
    repo = forgejo.ForgejoRepoSource(client, "apps", "coffee", "sha")

    slow = cpu_seconds(lambda: forgejo._search_archive(archive, "tea", "", 10))
    assert asyncio.run(repo.search("tea", "", 10)) == ([], False)
    assert max(busy) < slow / 4


def test_a_long_attachment(
    client: TestClient,
    storage: FakeStorage,  # noqa: F811
    busy: list[float],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    text = "line\n" * 2_000_000
    id = upload(client, "long.txt", text.encode()).json()["id"]
    calls = [
        DeltaToolCall("read_attachment", json.dumps({"file_id": id})),
        DeltaToolCall("search_attachment", json.dumps({"file_id": id, "query": "x"})),
    ]

    async def model(messages: list[ModelMessage], info: AgentInfo):
        if calls:
            yield {0: calls.pop(0)}
        else:
            yield "ok"

    agent = get_agent(agents.default, model_registry.default)
    with agent.override(model=FunctionModel(stream_function=model)):
        # The first turn also builds things that are kept for later ones.
        waiting, calls[:] = calls[:], []
        ask(client)
        calls[:] = waiting
        busy.clear()
        assert events(ask(client, attachment_ids=[id]).text)[-1] == ("done", {})
    assert calls == []
    assert max(busy) < cpu_seconds(lambda: text_service.count_lines(text)) / 4


def test_splitting_in_blocks_changes_no_line(monkeypatch: pytest.MonkeyPatch) -> None:
    text = "a\r\n\nb\rc\x0cd\n\n\ne f\u2028g\r\n" * 3 + "end"
    for size in range(1, len(text) + 2):
        monkeypatch.setattr(text_service, "SPLIT_CHARS", size)
        assert list(text_service.to_lines(text)) == text.splitlines()
