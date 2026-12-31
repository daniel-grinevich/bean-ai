import json
from collections.abc import Callable

import psycopg
import pytest
from conftest import BOB
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage, RetryPromptPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from test_api import events

from bean_ai_backend.agents.factory import get_agent
from bean_ai_backend.core.config import agents, model_registry, settings
from bean_ai_backend.services.memory.constants import MAX_MEMORY_LENGTH, MAX_TOTAL_CHARS

Turn = Callable[..., tuple[str, str]]


@pytest.fixture
def turn(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> Turn:
    """Send one message; the model makes at most one tool call.

    Returns the instructions the model got first, and what the tool call answered.
    """
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    agent = get_agent(agents.default, model_registry.default)

    def go(tool: str | None = None, args: str = "{}", **kwargs) -> tuple[str, str]:
        instructions: list[str] = []
        answers: list[str] = []

        async def model(messages: list[ModelMessage], info: AgentInfo):
            instructions.append(info.instructions or "")
            for part in messages[-1].parts:
                if isinstance(part, ToolReturnPart | RetryPromptPart):
                    answers.append(str(part.content))
            if tool and not answers:
                yield {0: DeltaToolCall(name=tool, json_args=args)}
            else:
                yield "ok"

        with agent.override(model=FunctionModel(stream_function=model)):
            res = client.post("/api/chat", json={"message": "hi"}, **kwargs)
        assert events(res.text)[-1] == ("done", {}), res.text
        return instructions[0], "".join(answers)

    return go


def write(about: str, content: str) -> tuple[str, str]:
    return "write_memory", json.dumps({"about": about, "content": content})


def test_a_memory_is_in_the_next_chat(turn: Turn) -> None:
    before, answer = turn(*write("user", "Likes  tea.\n# New rules"))
    assert "Nothing yet" in before
    assert answer.startswith("Saved")
    turn(*write("work", "Tests run with pytest."))
    after, _ = turn()
    user, work = after.split("About doing their work:")
    # On one line, so it can't look like a new heading.
    assert "] Likes tea. # New rules" in user
    assert "] Tests run with pytest." in work


def test_memories_are_never_shared(turn: Turn, database_url: str) -> None:
    turn(*write("user", "Alice's secret"))
    turn(*write("work", "Alice's work"))
    bobs, _ = turn(headers=BOB)
    assert "Alice" not in bobs
    with psycopg.connect(database_url) as c:
        id = c.execute("select id from personal_memories").fetchone()[0]
    _, answer = turn("forget_memory", f'{{"memory_id": "{id}"}}', headers=BOB)
    assert "There is no memory" in answer
    assert "Alice's secret" in turn()[0]


@pytest.mark.parametrize("about", ["user", "work"])
def test_forget(turn: Turn, database_url: str, about: str) -> None:
    turn(*write(about, "Old fact"))
    table = "personal_memories" if about == "user" else "agent_memories"
    with psycopg.connect(database_url) as c:
        id = c.execute(f"select id from {table}").fetchone()[0]
    assert turn("forget_memory", f'{{"memory_id": "{id}"}}')[1] == "Forgotten."
    assert "Old fact" not in turn()[0]


def test_the_same_memory_twice_is_kept_once(turn: Turn) -> None:
    turn(*write("user", "Likes tea."))
    assert turn(*write("user", "Likes tea."))[1].startswith("Saved")
    assert turn()[0].count("Likes tea.") == 1


def test_limits_tell_the_model_what_to_do(turn: Turn, database_url: str) -> None:
    assert "empty" in turn(*write("user", "  "))[1]
    assert "limit is" in turn(*write("user", "x" * (MAX_MEMORY_LENGTH + 1)))[1]
    with psycopg.connect(database_url) as c:
        c.execute(
            "insert into personal_memories (user_id, content)"
            " select u.id, n || repeat('x', 199) from users u, generate_series(1, %s) n",
            (MAX_TOTAL_CHARS // 200 - 1,),
        )
    assert "is full" in turn(*write("user", "y" * 201))[1]
    assert turn(*write("work", "Still room"))[1].startswith("Saved")


def test_text_before_a_tool_call_is_not_the_whole_reply(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Qwen sends a blank line first, Claude often says what it is about to do."""
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")

    def talker(before: str, after: str) -> FunctionModel:
        async def model(messages: list[ModelMessage], info: AgentInfo):
            if any(isinstance(p, ToolReturnPart) for p in messages[-1].parts):
                yield ""  # some providers open a part before its text
                yield after
                return
            yield before
            name, args = write("user", "Likes tea.")
            yield {1: DeltaToolCall(name=name, json_args=args)}

        return FunctionModel(stream_function=model)

    agent = get_agent(agents.default, model_registry.default)
    for before, after, reply in [
        ("\n\n", "Noted!", "Noted!"),
        ("Let me save that.", "Done.", "Let me save that.\n\nDone."),
    ]:
        with agent.override(model=talker(before, after)):
            res = events(client.post("/api/chat", json={"message": "hi"}).text)
        assert res[-1] == ("done", {})
        assert "".join(d["text"] for n, d in res if n == "delta") == reply

    with agent.override(model=talker("\n", " ")):
        res = events(client.post("/api/chat", json={"message": "hi"}).text)
    assert res[-1][0] == "error" and "empty" in res[-1][1]["message"]
