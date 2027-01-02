import json

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.models.openrouter import OpenRouterModel
from vllm_fake import vllm_running

from bean_ai_backend.agents.errors import AgentUnavailable
from bean_ai_backend.agents.factory import MissingApiKey, build_model, get_agent
from bean_ai_backend.core.config import agents, model_registry, settings
from bean_ai_backend.core.connections import Connections

CLAUDE = "claude-sonnet-5"
DEEPSEEK = "deepseek/deepseek-v4.1-flash-1017"
LOCAL = "qwen3-14b-abliterated"


def events(body: str) -> list[tuple[str, dict]]:
    out = []
    for block in body.strip().split("\n\n"):
        name, data = block.split("\n")
        out.append(
            (name.removeprefix("event: "), json.loads(data.removeprefix("data: ")))
        )
    return out


async def echo(messages: list[ModelMessage], info: AgentInfo):
    yield "hi "
    yield "there"


def test_health_reports_default_model(client: TestClient) -> None:
    assert client.get("/api/health").json() == {
        "status": "ok",
        "model": model_registry.default,
    }


def test_models_availability_follows_keys(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = client.get("/api/models").json()
    assert body["default"] == "claude-sonnet-5"
    assert [m["id"] for m in body["models"]] == [
        CLAUDE,
        "claude-opus-5-5",
        DEEPSEEK,
        "z-ai/glm-5.3",
        LOCAL,
        "qwen3-coder-30b",
        "qwen3.5-9b",
    ]
    assert body["models"][0] == {
        "id": CLAUDE,
        "label": "Claude Sonnet 5",
        "provider": "anthropic",
        "available": False,
    }
    assert not any(m["available"] for m in body["models"])

    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    client.app.state.connections = Connections(
        forgejo=None, vllm=vllm_running(LOCAL), storage=None
    )
    available = {
        m["id"]: m["available"] for m in client.get("/api/models").json()["models"]
    }
    assert available == {
        CLAUDE: True,
        "claude-opus-5-5": True,
        DEEPSEEK: False,
        "z-ai/glm-5.3": False,
        LOCAL: True,
        "qwen3-coder-30b": False,  # the GPUs run one at a time
        "qwen3.5-9b": False,
    }


@pytest.mark.parametrize("running", [None, "some-other-model"])
def test_a_local_model_that_is_not_running_is_unavailable(
    client: TestClient, caplog: pytest.LogCaptureFixture, running: str | None
) -> None:
    client.app.state.connections = Connections(
        forgejo=None, vllm=vllm_running(running), storage=None
    )
    models = client.get("/api/models").json()["models"]
    assert not next(m for m in models if m["id"] == LOCAL)["available"]
    assert (running or "marked unavailable") in caplog.text


def test_build_model_routes_by_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    monkeypatch.setattr(settings, "open_router_key", "test-key")
    claude = build_model(model_registry.get(CLAUDE))
    assert isinstance(claude, AnthropicModel)
    assert claude.model_name == "claude-sonnet-5"
    assert claude.settings == model_registry.get(CLAUDE).settings
    glm = build_model(model_registry.get("z-ai/glm-5.3"))
    assert isinstance(glm, OpenRouterModel)
    assert glm.model_name == "z-ai/glm-5.3"
    monkeypatch.setattr(settings, "vllm_url", "http://vllm.test:8000/")
    local = build_model(model_registry.get(LOCAL))
    assert type(local) is OpenAIChatModel
    assert local.base_url.rstrip("/") == "http://vllm.test:8000/v1"


def test_local_model_without_url_never_falls_back() -> None:
    with pytest.raises(AgentUnavailable, match="VLLM_URL"):
        build_model(model_registry.get(LOCAL))


@pytest.mark.parametrize(
    ("model_id", "env_var"),
    [(CLAUDE, "ANTHROPIC_API_KEY"), (DEEPSEEK, "OPEN_ROUTER_KEY")],
)
def test_missing_key_names_the_right_variable(
    model_id: str, env_var: str, client: TestClient
) -> None:
    with pytest.raises(MissingApiKey, match=env_var):
        get_agent(agents.default, model_id)
    res = client.post("/api/chat", json={"message": "hello", "model": model_id})
    assert events(res.text)[-1] == (
        "error",
        {
            "message": f"{env_var} is not set, so Bean can't reach {model_registry.get(model_id).label}."
        },
    )


def test_unknown_model_is_422(client: TestClient) -> None:
    res = client.post("/api/chat", json={"message": "hello", "model": "gpt-9"})
    assert res.status_code == 422
    assert "Unknown model" in res.text


def test_agents_lists_agents_yaml(client: TestClient) -> None:
    body = client.get("/api/agents").json()
    assert body["default"] == agents.default
    assert [a["id"] for a in body["agents"]] == list(agents.agents)
    assert body["agents"][0]["description"]


def test_unknown_agent_is_422(client: TestClient) -> None:
    res = client.post("/api/chat", json={"message": "hello", "agent": "nope"})
    assert res.status_code == 422
    assert "Unknown agent" in res.text


@pytest.mark.parametrize("agent_id", [None, "senior-dev-daniel"])
def test_chat_uses_requested_agent(
    agent_id: str | None, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    # Senior Dev Daniel refuses to run without the Forgejo settings, so its error event proves it was picked.
    with get_agent(agents.default, model_registry.default).override(
        model=FunctionModel(stream_function=echo)
    ):
        res = client.post("/api/chat", json={"message": "hello", "agent": agent_id})
    evs = events(res.text)
    if agent_id is None:
        assert evs[-1] == ("done", {})
    else:
        assert evs[-1] == (
            "error",
            {
                "message": "FORGEJO_URL, FORGEJO_TOKEN, FORGEJO_PERMS_TOKEN are not set, "
                "so this agent can't reach Forgejo."
            },
        )


@pytest.mark.parametrize("model_id", [None, DEEPSEEK])
def test_chat_uses_requested_model_and_records_it(
    model_id: str | None, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    monkeypatch.setattr(settings, "open_router_key", "test-key")
    expected = model_id or model_registry.default
    # Fail if the wrong agent is used: only the expected one gets the fake model.
    with get_agent(agents.default, expected).override(
        model=FunctionModel(stream_function=echo)
    ):
        res = client.post("/api/chat", json={"message": "hello", "model": model_id})
    evs = events(res.text)
    assert evs[0][1]["model"] == expected
    assert [e for e in evs if e[0] == "delta"] == [
        ("delta", {"text": "hi "}),
        ("delta", {"text": "there"}),
    ]
    assert evs[-1] == ("done", {})

    conv = client.get(f"/api/conversations/{evs[0][1]['conversation_id']}").json()
    assert [(m["role"], m["content"], m["model"]) for m in conv["messages"]] == [
        ("user", "hello", None),
        ("assistant", "hi there", expected),
    ]
