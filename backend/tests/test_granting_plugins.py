"""From the plugin folders to the prompt: a plugin is there after an admin grants it, and only then."""

from typing import get_args

import pytest
from conftest import ALICE, BOB
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from bean_ai_backend.agents.factory import get_agent
from bean_ai_backend.core.config import model_registry, settings
from bean_ai_backend.lib.plugins.manifest import Manifest
from bean_ai_backend.models.access import ConnectionAuth


def test_every_way_a_plugin_logs_in_fits_the_database() -> None:
    assert set(get_args(Manifest.model_fields["auth"].annotation)) == set(
        get_args(ConnectionAuth)
    )


def test_a_plugin_comes_and_goes_with_its_grant(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "admin_zitadel_ids", ["alice-sub"])
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    client.get("/api/me", headers=ALICE)
    client.get("/api/me", headers=BOB)
    connections = client.get("/api/admin/connections", headers=ALICE).json()
    forgejo = next(c["id"] for c in connections if c["name"] == "forgejo")
    people = client.get("/api/admin/people", headers=ALICE).json()
    bob = next(p["id"] for p in people if p["email"] == BOB["X-Forwarded-Email"])
    grant = f"/api/admin/people/{bob}/grants/{forgejo}"

    prompts: list[str] = []

    async def reply(messages: list[ModelMessage], info: AgentInfo):
        prompts.append(info.instructions or "")
        yield "ok"

    def sees_forgejo(who: dict[str, str]) -> bool:
        model = model_registry.default
        with get_agent("bean", model).override(
            model=FunctionModel(stream_function=reply)
        ):
            sent = client.post(
                "/api/chat",
                json={"message": "hi", "agent": "bean", "model": model},
                headers=who,
            )
        assert sent.status_code == 200, sent.text
        return "- forgejo:" in prompts[-1]

    assert not sees_forgejo(BOB)
    given = client.put(grant, json={"level": "control"}, headers=ALICE)
    assert given.status_code == 204
    assert sees_forgejo(BOB)
    # Managing grants gives an admin nothing by itself.
    assert not sees_forgejo(ALICE)
    assert client.delete(grant, headers=ALICE).status_code == 204
    assert not sees_forgejo(BOB)
