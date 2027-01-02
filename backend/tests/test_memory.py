import json
from collections.abc import Callable
from uuid import uuid4

import psycopg
import pytest
from conftest import BOB, learns
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage, RetryPromptPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from test_api import events

from bean_ai_backend.agents.factory import get_agent
from bean_ai_backend.agents.learner import learner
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


def decline(client: TestClient, id: str, **kwargs) -> int:
    return client.post(f"/api/memories/{id}/decline", **kwargs).status_code


def facts(result: list) -> list[str]:
    return [c["content"] for c in dict(result)["memory"]["saved"]]


def write(about: str, *facts: str) -> tuple[str, str]:
    return "write_memory", json.dumps({"about": about, "facts": facts})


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


def test_a_refused_fact_does_not_undo_the_others(turn: Turn) -> None:
    answer = turn(*write("user", "Likes tea.", "The PIN is 4471.", "Has a cat."))[1]
    assert "Saved 2 of 3." in answer
    assert "Fact 2 was not saved" in answer
    prompt = turn()[0]
    assert "Likes tea." in prompt and "Has a cat." in prompt
    assert "4471" not in prompt


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        write("user", "The PIN is 4471."),
        ("forget_memory", f'{{"memory_id": "{uuid4()}"}}'),
    ],
)
def test_a_model_that_keeps_trying_still_gets_to_reply(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tool: str, args: str
) -> None:
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")

    async def stubborn(messages: list[ModelMessage], info: AgentInfo):
        if len(messages) < 9:
            yield {0: DeltaToolCall(name=tool, json_args=args)}
        else:
            yield "I couldn't do that."

    agent = get_agent(agents.default, model_registry.default)
    with agent.override(model=FunctionModel(stream_function=stubborn)):
        res = events(client.post("/api/chat", json={"message": "hi"}).text)
    assert res[-1] == ("done", {})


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


@pytest.fixture
def say(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> Callable[[str], list]:
    """Send a message to a model that just says ok; returns the chat events."""
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    agent = get_agent(agents.default, model_registry.default)

    async def ok(messages: list[ModelMessage], info: AgentInfo):
        yield "ok"

    def go(message: str) -> list:
        with agent.override(model=FunctionModel(stream_function=ok)):
            return events(client.post("/api/chat", json={"message": message}).text)

    return go


def test_facts_are_learned_without_being_asked(
    say: Callable[[str], list], turn: Turn
) -> None:
    found = [
        ("I'm vegetarian", "The user is vegetarian."),
        # Not in the message: a small model repeating an example from its instructions.
        ("I'm a nurse", "The user is a nurse."),
    ]
    with learner.override(model=learns(*found)):
        first = say("i'm  vegetarian. Lunch ideas?")
        again = say("I'm vegetarian, remember?")
    assert facts(first) == ["The user is vegetarian."]
    assert first[-1] == ("done", {})
    assert "memory" not in dict(again)
    prompt = turn()[0]
    assert prompt.count("The user is vegetarian.") == 1
    assert "nurse" not in prompt
    assert "vegetarian" not in turn(headers=BOB)[0]


def test_a_failed_learner_keeps_the_reply_and_says_so(
    say: Callable[[str], list], caplog: pytest.LogCaptureFixture
) -> None:
    def broken(messages: list[ModelMessage], info: AgentInfo):
        raise RuntimeError("model down")

    with learner.override(model=FunctionModel(broken)):
        result = say("I'm vegetarian")
    assert "couldn't" in dict(result)["memory"]["problem"]
    assert result[-1] == ("done", {})
    assert "learning from a message failed" in caplog.text


def test_a_fact_that_is_too_long_is_not_called_a_full_memory(
    say: Callable[[str], list],
) -> None:
    long = "The user likes " + "x" * MAX_MEMORY_LENGTH
    with learner.override(
        model=learns(("I like", long), ("I like", "The user likes tea."))
    ):
        memory = dict(say("I like things"))["memory"]
    assert [m["content"] for m in memory["saved"]] == ["The user likes tea."]
    assert "couldn't save" in memory["problem"]


def test_a_full_memory_is_shown(say: Callable[[str], list], database_url: str) -> None:
    say("hi")
    with psycopg.connect(database_url) as c:
        c.execute(
            "insert into personal_memories (user_id, content)"
            " select u.id, n || repeat('x', 199) from users u, generate_series(1, %s) n",
            (MAX_TOTAL_CHARS // 200 - 1,),
        )
    with learner.override(
        model=learns(("I like tea", "The user likes tea." + "!" * 200))
    ):
        assert "full" in dict(say("I like tea"))["memory"]["problem"]


@pytest.mark.parametrize(
    "secret",
    [
        "The user's wifi password is hunter22.",
        "The PIN of the user's card is 4471.",
        "The user's API key is abc123.",
        "The user signs in with sk-live-8842abcd.",
    ],
)
def test_secrets_are_never_remembered(
    say: Callable[[str], list],
    turn: Turn,
    secret: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    assert "never saved" in turn(*write("user", secret))[1]
    with learner.override(
        model=learns(("hi", secret), ("hi", "The user likes pineapple."))
    ):
        assert facts(say("hi")) == ["The user likes pineapple."]
    assert secret not in turn()[0]
    assert secret not in caplog.text


def test_a_fact_bean_already_saved_is_not_learned_again(
    say: Callable[[str], list], turn: Turn
) -> None:
    turn(*write("user", "lives in Lisbon"))
    with learner.override(
        model=learns(("I live in Lisbon", "The user lives in Lisbon."))
    ):
        assert "memory" not in dict(say("I live in Lisbon"))


VEGETARIAN = ("I'm vegetarian", "The user is vegetarian.")


def test_a_fact_can_be_taken_back(
    say: Callable[[str], list], turn: Turn, client: TestClient
) -> None:
    with learner.override(model=learns(VEGETARIAN)):
        result = dict(say("I'm vegetarian"))
        [note] = result["memory"]["saved"]
        assert "vegetarian" in turn()[0]
        # Still under the reply after a reload.
        chat = f"/api/conversations/{result['start']['conversation_id']}"
        question, reply = client.get(chat).json()["messages"]
        assert (question["memories"], reply["memories"]) == ([], [note])

        assert decline(client, note["id"], headers=BOB) == 404
        assert "vegetarian" in turn()[0]
        assert decline(client, note["id"]) == 204
        assert "vegetarian" not in turn()[0]
        assert client.get(chat).json()["messages"][1]["memories"] == []
        # Not learned again by itself.
        assert "memory" not in dict(say("I'm vegetarian"))
        assert "vegetarian" not in turn()[0]


def test_a_declined_fact_the_user_asks_for_is_saved_again(
    turn: Turn, client: TestClient, database_url: str
) -> None:
    turn(*write("user", "Likes tea."))
    with psycopg.connect(database_url) as c:
        id = c.execute("select id from personal_memories").fetchone()[0]
    decline(client, str(id))
    assert "Likes tea." not in turn()[0]
    turn(*write("user", "Likes tea."))
    assert "Likes tea." in turn()[0]


def test_deleting_the_chat_keeps_the_fact(
    say: Callable[[str], list], turn: Turn, client: TestClient
) -> None:
    with learner.override(model=learns(VEGETARIAN)):
        id = dict(say("I'm vegetarian"))["start"]["conversation_id"]
    client.delete(f"/api/conversations/{id}")
    assert "vegetarian" in turn()[0]


def test_you_can_see_and_delete_everything(turn: Turn, client: TestClient) -> None:
    turn(*write("user", "Likes tea.", "Has a cat."))
    turn(*write("work", "Tests run with pytest."))

    def stored(**kwargs) -> dict[str, list[str]]:
        body = client.get("/api/memories", **kwargs).json()
        return {k: [m["content"] for m in notes] for k, notes in body.items()}

    def id_of(kind: str) -> str:
        return client.get("/api/memories").json()[kind][0]["id"]

    def delete(id: str, **kwargs) -> int:
        return client.delete(f"/api/memories/{id}", **kwargs).status_code

    assert stored() == {
        "user": ["Likes tea.", "Has a cat."],
        "work": ["Tests run with pytest."],
        "declined": [],
        "expired": [],
    }
    assert not any(stored(headers=BOB).values())

    decline(client, id_of("user"))
    assert stored()["user"] == ["Has a cat."]
    assert stored()["declined"] == ["Likes tea."]

    assert delete(id_of("work"), headers=BOB) == 404
    assert delete(id_of("work")) == delete(id_of("declined")) == 204
    assert stored() == {
        "user": ["Has a cat."],
        "work": [],
        "declined": [],
        "expired": [],
    }
    assert delete(str(uuid4())) == 404
