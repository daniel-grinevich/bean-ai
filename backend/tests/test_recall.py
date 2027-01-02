"""Finding things in earlier chats, with a grinder that knows a few topics."""

import json
from collections.abc import Callable
from itertools import pairwise

import httpx
import psycopg
import pytest
from conftest import BOB
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from test_api import events
from test_identity import chat

from bean_ai_backend.agents.factory import get_agent
from bean_ai_backend.core.config import agents, model_registry
from bean_ai_backend.lib.grinder import GrinderClient, GrinderError
from bean_ai_backend.lib.grinder.constants import DIMENSIONS, MAX_CHARS
from bean_ai_backend.services.chat import recall as recall_service
from bean_ai_backend.services.chat.recall import chunks

Search = Callable[..., str]
TOPICS = [("cat", "kitten"), ("car", "engine"), ("coffee", "espresso")]


class FakeGrinder:
    def __init__(self) -> None:
        self.requests: list[list[str]] = []
        self.status = 200

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer grd_test"
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"code": "nope"}})
        texts = json.loads(request.content)["input"]
        self.requests.append(texts)
        data = [{"index": i, "embedding": self.vector(t)} for i, t in enumerate(texts)]
        return httpx.Response(200, json={"data": data[::-1]})

    def vector(self, text: str) -> list[float]:
        words = [float(any(w in text.lower() for w in topic)) for topic in TOPICS]
        return [*words, 0.1, *[0.0] * (DIMENSIONS - len(TOPICS) - 1)]

    @property
    def embedded(self) -> int:
        return sum(len(r) for r in self.requests)


@pytest.fixture
def grinder(monkeypatch: pytest.MonkeyPatch) -> FakeGrinder:
    fake = FakeGrinder()
    monkeypatch.setattr(
        GrinderClient,
        "from_env",
        lambda: GrinderClient(
            "http://grinder.test",
            "grd_test",
            transport=httpx.MockTransport(fake.handle),
        ),
    )
    return fake


@pytest.fixture
def search(client: TestClient, fake_model: None) -> Search:
    """What search_history answers, in a new chat or the given one."""
    agent = get_agent(agents.default, model_registry.default)

    def go(question: str, conversation_id: str | None = None, **kwargs) -> str:
        answers: list[str] = []

        async def model(messages: list[ModelMessage], info: AgentInfo):
            found = [p for p in messages[-1].parts if isinstance(p, ToolReturnPart)]
            answers.extend(str(p.content) for p in found)
            if found:
                yield "ok"
            else:
                args = json.dumps({"question": question})
                yield {0: DeltaToolCall(name="search_history", json_args=args)}

        with agent.override(model=FunctionModel(stream_function=model)):
            res = client.post(
                "/api/chat",
                json={"message": "?", "conversation_id": conversation_id},
                **kwargs,
            )
        assert events(res.text)[-1] == ("done", {})
        return "".join(answers)

    return go


# `grinder` comes first everywhere: the app opens its connections when `client` starts.
def test_finds_by_meaning_and_links_to_the_message(
    grinder: FakeGrinder, client: TestClient, search: Search
) -> None:
    chat(client, "The engine makes a noise")
    id = chat(client, "My kitten is called Miso")[0][1]["conversation_id"]
    answer = search("What is the cat called?")
    first = answer.split("## ")[1]
    assert "My kitten is called Miso" in first
    assert "The user on 20" in first
    assert f"/c/{id}#m0" in first


def test_messages_are_embedded_once(
    grinder: FakeGrinder, client: TestClient, search: Search
) -> None:
    chat(client, "My kitten is called Miso")
    search("cat?")
    before = grinder.embedded
    search("cat?")
    # The first search's own two messages, and the question.
    assert grinder.embedded - before == 3


def test_never_finds_someone_elses_chats(
    grinder: FakeGrinder, client: TestClient, search: Search
) -> None:
    chat(client, "My kitten is called Miso")
    search("cat?")
    assert "no earlier chats" in search("cat?", headers=BOB)
    assert "Miso" not in search("cat?", headers=BOB)


def test_leaves_out_the_chat_it_is_in(
    grinder: FakeGrinder, client: TestClient, search: Search
) -> None:
    id = chat(client, "My kitten is called Miso")[0][1]["conversation_id"]
    assert "Miso" not in search("cat?", conversation_id=id)
    assert "Miso" in search("cat?")


def test_deleting_a_chat_deletes_its_vectors(
    grinder: FakeGrinder, client: TestClient, search: Search, database_url: str
) -> None:
    id = chat(client, "My kitten is called Miso")[0][1]["conversation_id"]
    search("cat?")
    client.delete(f"/api/conversations/{id}")
    with psycopg.connect(database_url) as c:
        assert c.execute("select count(*) from message_chunks").fetchone() == (0,)
    assert "Miso" not in search("cat?")


def test_without_grinder_it_searches_by_words_and_says_so(
    grinder: FakeGrinder,
    client: TestClient,
    search: Search,
    caplog: pytest.LogCaptureFixture,
) -> None:
    chat(client, "My kitten is called Miso")
    grinder.status = 503
    answer = search("kitten")
    assert "Miso" in answer and "exact words" in answer
    assert "grinder answered 503" in caplog.text
    assert "Nothing found" in search("feline")
    grinder.status = 200
    assert "exact words" not in search("cat?")


def test_grinder_not_set_up_still_searches_by_words(
    client: TestClient, search: Search
) -> None:
    chat(client, "My kitten is called Miso")
    assert "Miso" in search("kitten")


def test_a_big_backlog_is_done_in_parts(
    grinder: FakeGrinder,
    client: TestClient,
    search: Search,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(recall_service, "EMBED_MESSAGES_PER_SEARCH", 4)
    chat(client, "My kitten is called Miso")
    for i in range(3):
        chat(client, f"espresso {i}")
    first = search("cat?")
    assert "Miso" not in first and "Older chats" in first
    search("cat?")
    assert "Miso" in search("cat?")


def test_a_long_message_is_found_by_its_end(
    grinder: FakeGrinder, client: TestClient, search: Search
) -> None:
    chat(client, "blah " * 1_000 + "the kitten sleeps")
    answer = search("cat?")
    assert "the kitten sleeps" in answer
    assert len(answer) < 8_000


@pytest.mark.parametrize("length", [1, 200, 1_200, 1_201, 5_000])
def test_chunks_cover_the_whole_message(length: int) -> None:
    pieces = chunks("x" * length)
    assert pieces[0][0] == 0 and pieces[-1][1] == length
    assert all(b[0] < a[1] < b[1] for a, b in pairwise(pieces))


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_requests_stay_under_the_limit_and_bad_answers_are_errors(
    anyio_backend: str,
) -> None:
    fake = FakeGrinder()
    transport = httpx.MockTransport(fake.handle)
    async with GrinderClient("http://g.test", "grd_test", transport=transport) as g:
        vectors = await g.embed(["cat " * 1_000] * 7 + ["car"])
        assert len(fake.requests) == 2 and len(vectors) == 8
        assert all(sum(map(len, r)) <= MAX_CHARS for r in fake.requests)
        assert vectors[0][0] > 0.9 and vectors[-1][1] > 0.9
    short = httpx.MockTransport(lambda _: httpx.Response(200, json={"data": []}))
    async with GrinderClient("http://g.test", "grd_test", transport=short) as g:
        with pytest.raises(GrinderError):
            await g.embed(["cat"])
