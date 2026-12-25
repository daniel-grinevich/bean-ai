import json

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from bean_ai_backend.agents.factory import get_agent
from bean_ai_backend.core.config import agents, model_registry, settings
from bean_ai_backend.services.chat import conversations as conversation_service

BOB = {"X-Forwarded-User": "bob-sub", "X-Forwarded-Email": "bob@example.com"}

PROTECTED = [
    ("GET", "/api/me"),
    ("GET", "/api/models"),
    ("GET", "/api/agents"),
    ("GET", "/api/conversations"),
    ("GET", "/api/conversations/00000000-0000-0000-0000-000000000000"),
    ("DELETE", "/api/conversations/00000000-0000-0000-0000-000000000000"),
    ("POST", "/api/chat"),
]


async def echo(messages: list[ModelMessage], info: AgentInfo):
    yield "hi"


def chat(client: TestClient, message: str, **kwargs) -> list[tuple[str, dict]]:
    res = client.post("/api/chat", json={"message": message}, **kwargs)
    assert res.status_code == 200, res.text
    out = []
    for block in res.text.strip().split("\n\n"):
        name, data = block.split("\n")
        out.append(
            (name.removeprefix("event: "), json.loads(data.removeprefix("data: ")))
        )
    return out


@pytest.fixture
def fake_model(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    with get_agent(agents.default, model_registry.default).override(
        model=FunctionModel(stream_function=echo)
    ):
        yield


@pytest.mark.parametrize(("method", "path"), PROTECTED)
@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Forwarded-User": "alice-sub"},
        {"X-Forwarded-Email": "alice@example.com"},
        {"X-Forwarded-User": "  ", "X-Forwarded-Email": "alice@example.com"},
        {"X-Forwarded-User": "x" * 321, "X-Forwarded-Email": "alice@example.com"},
    ],
    ids=["none", "no-email", "no-user", "blank-user", "too-long"],
)
def test_every_route_but_health_needs_both_headers(
    client: TestClient, method: str, path: str, headers: dict[str, str]
) -> None:
    client.headers.clear()
    res = client.request(method, path, headers=headers, json={"message": "hi"})
    assert res.status_code == 401
    assert res.json() == {"detail": "Not logged in"}


def test_health_needs_no_login(client: TestClient) -> None:
    client.headers.clear()
    assert client.get("/api/health").status_code == 200


def test_me_creates_the_user_once_and_follows_email_changes(client: TestClient) -> None:
    assert client.get("/api/me").json() == {
        "email": "alice@example.com",
        "forgejo_username": None,
    }
    renamed = {
        "X-Forwarded-User": "alice-sub",
        "X-Forwarded-Email": "alice@new.example",
    }
    assert client.get("/api/me", headers=renamed).json()["email"] == "alice@new.example"


def test_conversations_belong_to_their_user(
    client: TestClient, fake_model: None
) -> None:
    evs = chat(client, "alice's secret")
    assert evs[-1] == ("done", {})
    conv_id = evs[0][1]["conversation_id"]

    # Bob sees none of it, and Alice's conversation looks like one that doesn't exist.
    assert client.get("/api/conversations", headers=BOB).json() == []
    assert client.get(f"/api/conversations/{conv_id}", headers=BOB).status_code == 404
    assert (
        client.delete(f"/api/conversations/{conv_id}", headers=BOB).status_code == 404
    )
    res = client.post(
        "/api/chat", json={"message": "hi", "conversation_id": conv_id}, headers=BOB
    )
    assert res.status_code == 404

    # Alice still has it, untouched.
    [summary] = client.get("/api/conversations").json()
    assert (summary["id"], summary["message_count"]) == (conv_id, 2)


def test_a_turn_continues_the_conversation(
    client: TestClient, fake_model: None
) -> None:
    conv_id = chat(client, "first")[0][1]["conversation_id"]
    res = client.post(
        "/api/chat", json={"message": "second", "conversation_id": conv_id}
    )
    assert res.text.rstrip().endswith("event: done\ndata: {}")

    detail = client.get(f"/api/conversations/{conv_id}").json()
    assert [(m["role"], m["content"]) for m in detail["messages"]] == [
        ("user", "first"),
        ("assistant", "hi"),
        ("user", "second"),
        ("assistant", "hi"),
    ]
    assert detail["title"] == "first"


def test_delete_removes_the_conversation(client: TestClient, fake_model: None) -> None:
    conv_id = chat(client, "bye")[0][1]["conversation_id"]
    assert client.delete(f"/api/conversations/{conv_id}").status_code == 204
    assert client.get(f"/api/conversations/{conv_id}").status_code == 404
    assert client.delete(f"/api/conversations/{conv_id}").status_code == 404


def test_malformed_conversation_id_is_422(client: TestClient) -> None:
    assert client.get("/api/conversations/not-a-uuid").status_code == 422
    res = client.post("/api/chat", json={"message": "hi", "conversation_id": "abc"})
    assert res.status_code == 422


def test_a_failed_save_is_an_error_not_done(
    client: TestClient, fake_model: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*args, **kwargs) -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(conversation_service, "record_turn", broken)
    evs = chat(client, "hello")
    assert evs[-1][0] == "error"
    assert "couldn't be saved" in evs[-1][1]["message"]
    assert ("done", {}) not in evs


def test_no_database_connection_is_held_while_the_reply_streams(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    pool = client.app.state.sessions.kw["bind"].pool  # type: ignore[attr-defined]
    checked_out: list[int] = []

    async def stream(messages: list[ModelMessage], info: AgentInfo):
        checked_out.append(pool.checkedout())
        yield "hi"

    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    with get_agent(agents.default, model_registry.default).override(
        model=FunctionModel(stream_function=stream)
    ):
        assert chat(client, "hello")[-1] == ("done", {})
    assert checked_out == [0]
