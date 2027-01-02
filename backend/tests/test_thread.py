"""Long chats and long tool results, on a model with the local coder's 24,576 tokens."""

import json
import logging
from collections.abc import Callable, Iterator
from itertools import pairwise
from pathlib import Path
from uuid import UUID

import psycopg
import pytest
from conftest import ALICE, BOB
from fastapi.testclient import TestClient
from pydantic_ai import Tool
from pydantic_ai.exceptions import ModelContextWindowExceededError
from pydantic_ai.messages import (
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from pydantic_ai.usage import RequestUsage
from test_api import events

from bean_ai_backend.agents.factory import get_agent
from bean_ai_backend.agents.llms import ModelEntry, load_registry
from bean_ai_backend.agents.summarizer import Summary, summarizer
from bean_ai_backend.agents.tools.engineering import file_text
from bean_ai_backend.core.config import agents, model_registry, settings
from bean_ai_backend.core.database import make_sessions, open_engine
from bean_ai_backend.lib.code_repos import RepoFile
from bean_ai_backend.models.message import Message
from bean_ai_backend.models.thread import ChatSummary
from bean_ai_backend.services.chat import notes, results, summaries, turns
from bean_ai_backend.services.chat import thread as thread_service
from bean_ai_backend.services.chat.budget import Budget
from bean_ai_backend.services.chat.constants import EXCERPT_CHARS
from bean_ai_backend.services.chat.conversations import (
    ConversationNotFound,
    messages_between,
)
from bean_ai_backend.services.chat.excerpts import find
from bean_ai_backend.services.chat.tokens import (
    last_measured,
    message_tokens,
    remember_estimate,
    text_tokens,
)

Call = tuple[str, dict[str, object]]
LOCAL_ROOM = 24_576 - 8_192
# Short enough to be shown whole.
SHORT = "a line of text\n" * 400
BIG = "\n".join(f"row {n} of the coffee report" for n in range(3_000))


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def entry(monkeypatch: pytest.MonkeyPatch) -> ModelEntry:
    """The default model, as small as the local coder."""
    entry = model_registry.get(model_registry.default)
    assert entry is not None
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    monkeypatch.setattr(entry, "context_tokens", 24_576)
    monkeypatch.setattr(entry, "settings", {"max_tokens": 8_192})
    return entry


class Chat:
    """Talks to a scripted model. `requests` is every prompt it got, `answers` every tool result."""

    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.requests: list[list[ModelMessage]] = []
        self.answers: list[str] = []
        self.id: str | None = None

    def say(
        self, message: str, *steps: list[Call], reply: str = "ok", **kwargs
    ) -> list:
        """One turn: the model makes each step's calls, all of a step at once, and then replies."""
        left = list(steps)
        self.requests, self.answers = [], []

        async def model(messages: list[ModelMessage], info: AgentInfo):
            self.requests.append(messages)
            for part in messages[-1].parts:
                if isinstance(part, ToolReturnPart):
                    self.answers.append(str(part.content))
            if left:
                yield {
                    i: DeltaToolCall(name, json.dumps(args), tool_call_id=f"c{i}")
                    for i, (name, args) in enumerate(left.pop(0))
                }
            else:
                yield reply

        async def report(name: str = "a") -> str:
            return BIG

        async def read(n: int) -> str:
            return SHORT

        async def small(name: str = "a") -> str:
            return "a short answer"

        agent = get_agent(agents.default, model_registry.default)
        with agent.override(
            model=FunctionModel(stream_function=model),
            tools=[Tool(report), Tool(read), Tool(small)],
        ):
            res = self.client.post(
                "/api/chat",
                json={"message": message, "conversation_id": self.id},
                **kwargs,
            )
        out = events(res.text)
        if out[0][0] == "start":
            self.id = out[0][1]["conversation_id"]
        return out

    @property
    def prompt(self) -> str:
        """The first prompt of the last turn, as text."""
        return "\n".join(
            str(p.content)
            for m in self.requests[0]
            for p in m.parts
            if isinstance(p, UserPromptPart | TextPart | ToolReturnPart)
        )


@pytest.fixture
def chat(client: TestClient, entry: ModelEntry) -> Chat:
    return Chat(client)


class Summarizer:
    def __init__(self) -> None:
        self.asked: list[str] = []
        self.broken = False

    async def answer(
        self, messages: list[ModelMessage], info: AgentInfo
    ) -> ModelResponse:
        self.asked.append(str(messages[-1].parts[-1].content))
        if self.broken:
            raise RuntimeError("model down")
        n = len(self.asked)
        made = Summary(summary=f"Long summary {n}.", headline=f"Headline {n}")
        return ModelResponse(parts=[TextPart(made.model_dump_json())])


@pytest.fixture
def summarized() -> Iterator[Summarizer]:
    fake = Summarizer()
    with summarizer.override(model=FunctionModel(fake.answer)):
        yield fake


def rows(url: str, query: str) -> list[tuple]:
    with psycopg.connect(url) as c:
        return c.execute(query.encode()).fetchall()


def ranges(url: str) -> list[tuple]:
    return rows(
        url,
        "select first_position, last_position from chat_summaries order by first_position",
    )


# --- saved results ---


def test_a_long_result_is_saved_and_can_be_opened(
    chat: Chat, database_url: str
) -> None:
    chat.say(
        "report?",
        [("report", {}), ("small", {})],
        [("open_result", {"number": 1, "start_line": 2_001})],
        [("open_result", {"number": 1, "find": "row 2999 "})],
        [("open_result", {"number": 7})],
    )
    preview, small, part, found, missing = chat.answers
    assert preview.startswith("[Result 1 from report: ")
    assert "3,000 lines" in preview and "row 0 " in preview
    assert len(preview) < 1_300
    assert small == "a short answer"
    assert part.startswith("2001: row 2000 of")
    assert found == "3000: row 2999 of the coffee report"
    assert missing == "There is no result 7 in this chat."
    assert rows(database_url, "select number, tool, content from tool_results") == [
        (1, "report", BIG)
    ]
    # The saved history has the preview too, and a later turn can still open the rest.
    chat.say("and?", [("open_result", {"number": 1, "find": "row 1042"})])
    assert "[Result 1 from report" in chat.prompt
    assert BIG not in chat.prompt
    assert chat.answers == ["1043: row 1042 of the coffee report"]


def test_results_saved_at_the_same_time_get_their_own_numbers(chat: Chat) -> None:
    chat.say("go", [("report", {"name": n}) for n in "abcd"])
    numbers = {a.split(" from")[0] for a in chat.answers}
    assert numbers == {f"[Result {n}" for n in (1, 2, 3, 4)}


def test_a_big_model_gets_the_whole_result(
    chat: Chat, entry: ModelEntry, monkeypatch: pytest.MonkeyPatch, database_url: str
) -> None:
    monkeypatch.setattr(entry, "context_tokens", 1_000_000)
    chat.say("report?", [("report", {})])
    assert chat.answers == [BIG]
    assert rows(database_url, "select 1 from tool_results") == []


def test_a_result_that_cannot_be_saved_does_not_end_the_turn(
    chat: Chat, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def broken(*args: object) -> int:
        raise RuntimeError("database down")

    monkeypatch.setattr(results, "save", broken)
    out = chat.say("report?", [("report", {})], [("report", {})])
    assert out[-1] == ("done", {})
    # Not "you already have this": the second call may work.
    assert all("saving it failed" in a and "row 0 " in a for a in chat.answers)
    assert "saving a result of report failed" in caplog.text
    assert "coffee report" not in caplog.text


def test_the_same_call_twice_in_a_turn_is_not_run_again(
    chat: Chat, database_url: str
) -> None:
    chat.say(
        "go",
        [("report", {"name": "x"}), ("small", {})],
        [("report", {"name": "x"}), ("small", {}), ("small", {"name": "b"})],
    )
    again, small, other = chat.answers[2:]
    assert "already have this" in again and "see result 1" in again
    assert "already have this" in small and "above" in small
    assert other == "a short answer"
    assert rows(database_url, "select count(*) from tool_results") == [(1,)]
    # A new turn may ask again.
    chat.say("go", [("small", {})])
    assert chat.answers == ["a short answer"]


def test_one_turn_can_only_open_so_much(chat: Chat) -> None:
    chat.say("go", [("report", {})])
    steps = [
        [("open_result", {"number": 1, "start_line": 1 + 300 * n})] for n in range(6)
    ]
    assert chat.say("read it all", *steps)[-1] == ("done", {})
    budget = Budget(LOCAL_ROOM)
    assert "as much as fits in one turn" in chat.answers[-1]
    assert "row 0 " in chat.answers[0]
    shown = sum(len(a) for a in chat.answers if "as much as fits" not in a)
    assert budget.result_chars < shown <= budget.open_chars + 1_000
    # The next turn starts again.
    chat.say("more", [("open_result", {"number": 1})])
    assert chat.answers[0].startswith("1: row 0")


def test_many_results_in_one_turn_still_fit(chat: Chat) -> None:
    steps = [[("report", {"name": f"{n}-{i}"}) for i in range(8)] for n in range(6)]
    assert chat.say("go", *steps)[-1] == ("done", {})
    assert all(message_tokens(r) < LOCAL_ROOM for r in chat.requests)


def test_old_turns_make_way_for_results(
    chat: Chat, summarized: Summarizer, database_url: str
) -> None:
    long_turns(chat, 5)
    assert ranges(database_url) == []
    steps = [[("read", {"n": n})] for n in range(6)]
    assert chat.say("go", *steps)[-1] == ("done", {})
    assert all(message_tokens(r) < LOCAL_ROOM for r in chat.requests)
    assert "question 0 " in chat.prompt
    last = str(chat.requests[-1][0].parts[0].content)
    assert "Messages 0–" in last and "not summarized yet" in last
    # Everything this turn read is still in front of the model, whole.
    assert all(a == SHORT for a in chat.answers)
    kept = [p for m in chat.requests[-1] for p in m.parts]
    assert sum(getattr(p, "content", "") == SHORT for p in kept) == len(steps)


# --- other people ---


def test_bob_cannot_reach_alices_chat(chat: Chat, client: TestClient) -> None:
    chat.say("my secret", [("report", {}), ("update_note", {"note": "Alice's goal"})])
    bob = Chat(client)
    bob.say("hi", headers=BOB)
    bob.say(
        "?",
        [("open_result", {"number": 1}), ("open_messages", {"first": 0, "last": 9})],
        headers=BOB,
    )
    assert bob.answers[0] == "There is no result 1 in this chat."
    assert "hi" in bob.answers[1]
    assert "secret" not in bob.answers[1]
    assert "Alice" not in bob.prompt
    # Another chat of Alice's own doesn't see them either.
    other = Chat(client)
    other.say("hello", [("open_result", {"number": 1})])
    assert other.answers == ["There is no result 1 in this chat."]
    assert "Alice's goal" not in other.prompt


@pytest.mark.anyio
async def test_the_services_check_the_owner_themselves(
    chat: Chat, client: TestClient, database_url: str, summarized: Summarizer
) -> None:
    chat.say("my secret", [("report", {}), ("update_note", {"note": "Goal"})])
    client.get("/api/me", headers=BOB)
    users = dict(rows(database_url, "select zitadel_sub, id from users"))
    bob, alice = users[BOB["X-Forwarded-User"]], users[ALICE["X-Forwarded-User"]]
    conv = UUID(chat.id)
    async with open_engine(database_url) as engine:
        sessions = make_sessions(engine)
        async with sessions.begin() as session:
            assert await results.get(session, alice, conv, 1) is not None
            assert await results.get(session, bob, conv, 1) is None
            assert len(await messages_between(session, alice, conv, 0, 9)) == 2
            assert await messages_between(session, bob, conv, 0, 9) == []
            assert (await thread_service.load(session, alice, conv)).note == "Goal"
            assert (await thread_service.load(session, bob, conv)).note is None
            with pytest.raises(ConversationNotFound):
                await results.save(session, bob, conv, "t", "x")
            with pytest.raises(ConversationNotFound):
                await notes.replace(session, bob, conv, "x")
        await summaries.summarize(
            sessions, bob, conv, FunctionModel(summarized.answer), "vllm", Budget(10)
        )
    assert summarized.asked == []
    assert ranges(database_url) == []


@pytest.mark.anyio
async def test_text_that_postgres_refuses_is_still_saved(
    chat: Chat, database_url: str
) -> None:
    chat.say("hi")
    [(user,)] = rows(database_url, "select id from users")
    async with (
        open_engine(database_url) as engine,
        make_sessions(engine).begin() as session,
    ):
        await results.save(session, user, UUID(chat.id), "t", "a\x00b\ud800c")
    assert rows(database_url, "select content, size from tool_results") == [("ab?c", 4)]


# --- the note ---


def test_the_note_is_in_the_next_turn_of_this_chat(
    chat: Chat, client: TestClient, database_url: str
) -> None:
    chat.say("hi", [("update_note", {"note": "Goal: a menu app."})])
    assert chat.answers == ["Saved."]
    chat.say("go on", [("update_note", {"note": "Goal: a kiosk."})])
    assert "Goal: a menu app." in chat.prompt
    chat.say("go on", [("update_note", {"note": "x" * 2_001})])
    assert "Goal: a kiosk." in chat.prompt and "menu app" not in chat.prompt
    assert "2001 characters" in chat.answers[0]
    other = Chat(client)
    other.say("hi")
    assert "kiosk" not in other.prompt
    # It is added to the prompt, not to what is saved.
    [(saved,)] = rows(
        database_url,
        f"select model_history::text from conversations where id = '{chat.id}'",
    )
    assert "Your own notes" not in saved
    chat.say("clear it", [("update_note", {"note": ""})])
    chat.say("still there?")
    assert "kiosk" not in chat.prompt


# --- summaries ---


def long_turns(chat: Chat, count: int, start: int = 0) -> None:
    """Each turn is about 2,000 tokens, with a tool call in it."""
    for n in range(start, start + count):
        out = chat.say(
            f"question {n} " + "about the coffee " * 200,
            [("small", {})],
            reply=f"answer {n} " + "it is in the kitchen " * 170,
        )
        assert out[-1] == ("done", {})


def test_a_chat_that_is_summarized_twice(
    chat: Chat, summarized: Summarizer, database_url: str, client: TestClient
) -> None:
    budget = Budget(LOCAL_ROOM)
    sizes: list[int] = []
    turn = 0
    while len(ranges(database_url)) < 2:
        long_turns(chat, 1, turn)
        sizes.append(message_tokens(chat.requests[0]))
        turn += 1
        assert turn < 20
    (first, last), (next_first, next_last) = ranges(database_url)
    assert first == 0 and next_first == last + 1
    assert max(sizes) < budget.room

    chat.say("what now?")
    # It went down a lot, and not by leaving messages out.
    assert message_tokens(chat.requests[0]) < budget.summarize_down_to
    assert f"Messages 0–{last}: Long summary 1." in chat.prompt
    assert f"Messages {next_first}–{next_last}: Long summary 2." in chat.prompt
    assert "not summarized yet" not in chat.prompt
    assert "question 0 " not in chat.prompt
    assert f"question {turn - 1} " in chat.prompt
    # No call without its result, and no result without its call.
    parts = [p for m in chat.requests[0] for p in m.parts]
    calls = [p for p in parts if isinstance(p, ToolCallPart)]
    answers = [p for p in parts if isinstance(p, ToolReturnPart)]
    assert len(calls) == len(answers) > 0
    # The start of the prompt is the same until there is a new summary.
    before = chat.requests[0]
    chat.say("and now?")
    assert chat.requests[0][: len(before)][0].parts[0].content == (
        before[0].parts[0].content
    )

    # The messages and the history are all still there.
    messages = client.get(f"/api/conversations/{chat.id}").json()["messages"]
    assert len(messages) == 2 * (turn + 2)
    assert messages[0]["content"].startswith("question 0 ")
    [(history,)] = rows(database_url, "select model_history from conversations")
    assert len(thread_service.split(history_of(history))) == turn + 2

    chat.say("look", [("open_messages", {"first": 0, "last": last})])
    assert chat.answers[0].startswith("Message 0, the user: question 0 ")
    assert "Go on with first=" in chat.answers[0]

    # The next round goes on where this one stopped.
    while len(ranges(database_url)) < 3:
        long_turns(chat, 1, turn)
        assert message_tokens(chat.requests[0]) < budget.room
        turn += 1
        assert turn < 20
    assert all(b[0] == a[1] + 1 for a, b in pairwise(ranges(database_url)))


def test_details_a_summary_lost_come_back_with_the_question(
    chat: Chat, summarized: Summarizer, database_url: str, client: TestClient
) -> None:
    chat.say("The gasket is part K-417. Order it from Rossi.")
    long_turns(chat, 8, 1)
    assert ranges(database_url)
    chat.say("Which part was the gasket?")
    assert "Message 0, the user: The gasket is part K-417." in chat.prompt
    # After everything else, so the prompt before it can be reused.
    assert chat.prompt.index("K-417") > chat.prompt.index("question 8 ")
    assert message_tokens(chat.requests[0]) < LOCAL_ROOM

    # Only for the model, and only in this turn.
    [(history,)] = rows(database_url, "select model_history from conversations")
    assert json.dumps(history).count("K-417") == 1
    chat.say("Thanks!")
    assert "K-417" not in chat.prompt
    messages = client.get(f"/api/conversations/{chat.id}").json()["messages"]
    assert messages[-2]["content"] == "Thanks!"


def test_excerpts_never_come_from_another_chat(
    chat: Chat, summarized: Summarizer, database_url: str
) -> None:
    chat.say("The gasket is part K-417.")
    chat.id = None
    long_turns(chat, 9)
    assert ranges(database_url)
    chat.say("Which part was the gasket?")
    assert "K-417" not in chat.prompt


def said(*texts: str) -> list[Message]:
    return [
        Message(position=i, role="assistant" if i % 2 else "user", content=text)
        for i, text in enumerate(texts)
    ]


FILLER = [f"The pump number {n} builds up pressure in the machine." for n in range(20)]


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Which gasket do I need?", [20]),
        ("what about GASKETS", [20]),
        ("tell me about K-417", [20]),
        ("and the boiler?", [21]),
        ("the machine", []),
        ("", []),
        ("?!", []),
    ],
)
def test_excerpts_go_by_telling_words(question: str, expected: list[int]) -> None:
    messages = said(*FILLER, "The gasket is K-417.", "The boiler holds two litres.")
    assert [e.position for e in find(messages, question)] == expected


def test_excerpts_stay_short() -> None:
    messages = said(
        *(f"gasket {n} " + "x" * 5_000 for n in range(40)),
        *(f"Line {n} is about pump {n}." for n in range(400)),
    )
    found = find(messages, "gasket")
    assert found
    assert sum(len(e.text) for e in found) <= EXCERPT_CHARS
    assert [e.position for e in found] == sorted(e.position for e in found)


def history_of(value: list) -> list[ModelMessage]:
    return ModelMessagesTypeAdapter.validate_json(json.dumps(value))


def test_a_failing_summary_keeps_the_chat_working(
    chat: Chat,
    summarized: Summarizer,
    database_url: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    summarized.broken = True
    long_turns(chat, 14)
    assert len(summarized.asked) > 3
    assert ranges(database_url) == []
    assert "summarizing failed" in caplog.text
    assert "older turns are left out of the prompt" in caplog.text
    assert "coffee" not in caplog.text
    # What doesn't fit is left out, and the model knows where to find it.
    assert "not summarized yet" in str(chat.requests[-1][0].parts[0].content)
    assert "question 13 " in chat.prompt and "question 0 " not in chat.prompt
    assert all(message_tokens(r) < LOCAL_ROOM for r in chat.requests)

    summarized.broken = False
    long_turns(chat, 1, 14)
    assert ranges(database_url)[0][0] == 0
    chat.say("now?")
    assert "Long summary" in chat.prompt
    assert "not summarized yet" not in chat.prompt


def test_summaries_come_from_the_chats_own_model(
    chat: Chat, entry: ModelEntry, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A private chat on the local model must not reach another one."""
    monkeypatch.setattr(entry, "provider", "vllm")
    monkeypatch.setattr(entry, "model", "the-local-one")
    monkeypatch.setattr(settings, "vllm_url", "http://vllm.test")
    used: list[tuple[str, str]] = []

    async def spy(
        sessions: object, user: object, conv: object, model, provider: str, budget
    ) -> None:
        used.append((model.model_name, provider))

    monkeypatch.setattr(turns, "summarize", spy)

    async def unlocked(*args: object) -> str:
        return entry.id

    monkeypatch.setattr("bean_ai_backend.routers.chat.get_or_lock_model", unlocked)
    assert chat.say("private")[-1] == ("done", {})
    assert used == [("the-local-one", "vllm")]


def test_saved_results_stay_findable_in_a_summary(
    chat: Chat, summarized: Summarizer, database_url: str
) -> None:
    chat.say("report?", [("report", {})])
    long_turns(chat, 8, 1)
    [(content, headline), *_] = rows(
        database_url,
        "select content, headline from chat_summaries order by first_position",
    )
    assert content.endswith("(Saved results: 1)")
    assert headline.endswith("(Saved results: 1)")


def test_a_message_that_cannot_fit_says_so(
    chat: Chat,
    entry: ModelEntry,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(entry, "context_tokens", 4_096)
    name, data = chat.say("word " * 1_590)[-1]
    assert name == "error"
    assert "too long for Claude Sonnet 5" in data["message"]
    assert chat.requests == []
    assert "doesn't fit" in caplog.text


def test_the_providers_own_limit_says_the_same(
    client: TestClient, entry: ModelEntry, caplog: pytest.LogCaptureFixture
) -> None:
    async def full(messages: list[ModelMessage], info: AgentInfo):
        raise ModelContextWindowExceededError("m", "secret words of the prompt")
        yield ""

    agent = get_agent(agents.default, model_registry.default)
    with agent.override(model=FunctionModel(stream_function=full)):
        res = events(client.post("/api/chat", json={"message": "hi"}).text)
    assert res[-1][0] == "error" and "too long" in res[-1][1]["message"]
    assert "secret words" not in caplog.text


def summary(first: int, last: int, size: int = 1_000) -> ChatSummary:
    return ChatSummary(
        first_position=first,
        last_position=last,
        content="w" * size,
        headline=f"About {first}",
    )


def test_old_summaries_shrink_to_a_line_and_keep_their_range() -> None:
    made = [summary(n * 10, n * 10 + 9) for n in range(5)]
    lines = thread_service.summary_lines(made, 800)
    assert lines[0] == "Messages 0–9: About 0"
    assert lines[-1].startswith("Messages 40–49: www")
    assert sum(text_tokens(line) for line in lines) <= 800

    many = [summary(n * 10, n * 10 + 9) for n in range(200)]
    lines = thread_service.summary_lines(many, 800)
    assert lines[0].endswith("older, no summary shown.")
    assert lines[0].startswith("Messages 0–")
    end = int(lines[0].split("–")[1].split(":")[0])
    assert lines[1].startswith(f"Messages {end + 1}–")
    assert "www" in lines[-1]
    # The newest is always there in full, so it can go over by one summary.
    assert sum(text_tokens(line) for line in lines) <= 800 + 300


def asked(text: str) -> list[ModelMessage]:
    return [
        ModelRequest(parts=[UserPromptPart(text)]),
        ModelResponse(parts=[TextPart("ok")]),
    ]


def test_positions_are_right_when_the_history_misses_a_turn() -> None:
    """Two tabs answered at once: both are in the messages, one is in the history."""
    texts = ["a", "again", "lost", "again", "b"]
    messages = [
        Message(position=2 * n + i, role=role, content=text if not i else "ok")
        for n, text in enumerate(texts)
        for i, role in enumerate(("user", "assistant"))
    ]
    history = [m for t in ["a", "again", "again", "b"] for m in asked(t)]
    placed = thread_service.place(history, messages)
    assert [(t.first, t.last) for t in placed] == [(0, 1), (2, 3), (6, 7), (8, 9)]


# --- budgets and estimates ---


def test_budgets_follow_the_model() -> None:
    small, big = (
        Budget.for_model(model_registry.get(id))
        for id in ("qwen3-coder-30b", "claude-sonnet-5")
    )
    assert small.room == LOCAL_ROOM
    assert 12_900 < small.summarize_at < 13_200
    assert 6_000 < small.summarize_down_to < 6_200
    assert 780 < small.summaries < 830
    assert big.summarize_at > 700_000
    assert big.result_chars == 100_000


def test_a_models_file_without_context_sizes_still_loads(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    file = tmp_path / "models.yaml"
    file.write_text(
        "default: a\nmodels:\n"
        "  - {id: a, label: A, provider: vllm, model: a, settings: {max_tokens: 64000}}\n"
    )
    with caplog.at_level(logging.WARNING):
        entry = load_registry(file).get("a")
    assert "a has no context_tokens" in caplog.text
    assert entry is not None and Budget.for_model(entry).room == 24_576 // 2


def test_what_the_model_counted_corrects_the_estimate() -> None:
    response = ModelResponse(
        parts=[TextPart("ok")], usage=RequestUsage(input_tokens=1_500)
    )
    assert last_measured([response]) == (1.0, 0)
    remember_estimate(response, 1_000, 300)
    assert last_measured([response]) == (1.5, 300)
    # Too high only means a summary comes early.
    remember_estimate(response, 3_000, 300)
    assert last_measured([response]) == (1.0, 300)


def test_a_repo_file_comes_in_parts_without_losing_a_line() -> None:
    text = "".join(f"line {n}\n" for n in range(1, 101))
    file = RepoFile(data=text.encode(), size=len(text))
    read: Callable[[int], str] = lambda start: file_text(file, "a.py", start, 300)
    assert file_text(file, "a.py", 1, 10_000) == text
    got, start = "", 1
    while start:
        shown, note = read(start).rsplit("\n\n[", 1)
        got += shown
        start = (
            int(note.split("start_line=")[1].rstrip(".]"))
            if "start_line" in note
            else 0
        )
    assert got == text
    assert read(101) == "a.py has lines 1 to 100."
    long = RepoFile(data=b"x" * 500, size=500)
    assert "too long to show" in file_text(long, "min.js", 1, 300)
