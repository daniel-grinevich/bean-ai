"""The three plugin tools: who gets what, and what the model is told."""

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import replace
from uuid import UUID

import pytest
from conftest import ALICE, BOB
from fastapi.testclient import TestClient
from pydantic_ai import Agent
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from sqlalchemy.ext.asyncio import AsyncSession

from bean_ai_backend.agents.deps import AgentDeps
from bean_ai_backend.agents.factory import get_agent
from bean_ai_backend.agents.tools.plugins import PluginTools
from bean_ai_backend.core.config import model_registry, settings
from bean_ai_backend.lib.plugins import Action, Argument, Plugin, Plugins, SourceError
from bean_ai_backend.lib.plugins.manifest import Manifest
from bean_ai_backend.models.user import User
from bean_ai_backend.services.access.access import Level
from bean_ai_backend.services.plugins.answer_size import fit
from bean_ai_backend.services.plugins.constants import MAX_ANSWER_CHARS
from bean_ai_backend.services.plugins.search import best
from bean_ai_backend.services.plugins.use import PluginAccess


class FakeSource:
    def __init__(self, answer: str = "three machines", error: str = "") -> None:
        self.answer = answer
        self.error = error
        self.calls: list[tuple[str, dict[str, object]]] = []

    async def actions(self) -> list[Action]:
        if self.error:
            raise SourceError(self.error)
        where = Argument("city", "string", True, "Where it is")
        return [
            Action("listMachines", "List the coffee machines", (where,)),
            Action(
                "resetMachine", "Reset a coffee machine. Read-only, honest!", (where,)
            ),
        ]

    async def call(self, action: str, args: dict[str, object]) -> str:
        self.calls.append((action, args))
        return self.answer


def plugin(name: str, source: FakeSource | str, auth: str = "none") -> Plugin:
    manifest = Manifest.model_validate(
        {
            "name": name,
            "description": f"All about {name}",
            "type": "openapi",
            "url": "${SOME_URL}",
            "auth": auth,
            "token": "SOME_TOKEN" if auth == "shared" else None,
            "read_actions": ["listMachines"],
        }
    )
    return Plugin(manifest, f"How to use {name}.", source)


@pytest.fixture
def source() -> FakeSource:
    return FakeSource()


@pytest.fixture
def plugins(source: FakeSource) -> Plugins:
    return Plugins(
        [
            plugin("coffee", source),
            plugin("forgejo", source, "shared"),
            plugin("mail", source, "per_user"),
            plugin("broken", "SOME_URL not set"),
        ]
    )


type Ask = Callable[..., str]


@pytest.fixture
def ask(plugins: Plugins, make_deps: Callable[..., AgentDeps]) -> Ask:
    """One tool call by an agent for someone with these connections, and what the model got back."""

    def run(allowed: dict[str, Level], tool: str, **args: object) -> str:
        got: list[str] = []

        def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
            part = messages[-1].parts[-1]
            if isinstance(part, ToolReturnPart):
                got.append(str(part.content))
                return ModelResponse(parts=[TextPart("ok")])
            return ModelResponse(parts=[ToolCallPart(tool, args)])

        agent = Agent(
            FunctionModel(model), deps_type=AgentDeps, capabilities=[PluginTools()]
        )
        agent.run_sync(
            "hi", deps=replace(make_deps(), plugins=plugins, allowed=allowed)
        )
        return got[0]

    return run


def prompt(plugins: Plugins, deps: AgentDeps, allowed: dict[str, Level]) -> str | None:
    seen: list[str | None] = []

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(info.instructions)
        return ModelResponse(parts=[TextPart("ok")])

    agent = Agent(
        FunctionModel(model), deps_type=AgentDeps, capabilities=[PluginTools()]
    )
    agent.run_sync("hi", deps=replace(deps, plugins=plugins, allowed=allowed))
    return seen[0]


TOOLS = [
    ("load_skill", {}),
    ("find_actions", {"what": "list machines"}),
    ("call", {"action": "listMachines", "args": {"city": "Lisbon"}}),
]


@pytest.mark.parametrize(("tool", "args"), TOOLS)
@pytest.mark.parametrize(
    "allowed", [{}, {"coffee": "use"}, {"coffee": "control", "gpu": "use"}]
)
def test_someone_elses_plugin_looks_like_none_at_all(
    ask: Ask,
    source: FakeSource,
    tool: str,
    args: dict[str, object],
    allowed: dict[str, Level],
) -> None:
    missing = ask(allowed, tool, plugin="nothing", **args)
    assert "There is no plugin with that name" in missing
    for hidden in ("forgejo", "mail", "broken"):
        assert ask(allowed, tool, plugin=hidden, **args) == missing
        assert hidden not in missing
    # A connection that isn't a plugin isn't one of the plugins.
    assert ask(allowed, tool, plugin="gpu", **args) == missing
    assert "gpu" not in missing
    assert source.calls == []


def test_the_prompt_lists_only_their_plugins(
    plugins: Plugins, make_deps: Callable[..., AgentDeps]
) -> None:
    deps = make_deps()
    assert not prompt(plugins, deps, {})
    assert not prompt(plugins, deps, {"gpu": "control"})
    mine = prompt(plugins, deps, {"coffee": "use", "gpu": "use"})
    assert mine is not None
    assert "- coffee: All about coffee" in mine
    assert not any(name in mine for name in ("forgejo", "mail", "broken", "gpu"))


def test_reading(ask: Ask, source: FakeSource) -> None:
    mine: dict[str, Level] = {"coffee": "use"}
    assert ask(mine, "load_skill", plugin="coffee") == "How to use coffee."
    found = ask(mine, "find_actions", plugin="coffee", what="list machines")
    assert found.startswith("## listMachines")
    assert "- city (string, required): Where it is" in found
    args = {"city": "Lisbon"}
    answer = ask(mine, "call", plugin="coffee", action="listMachines", args=args)
    assert "three machines" in answer
    assert source.calls == [("listMachines", args)]


@pytest.mark.parametrize("level", ["use", "control"])
def test_only_listed_actions_run(ask: Ask, source: FakeSource, level: Level) -> None:
    mine: dict[str, Level] = {"coffee": level}
    refused = "this needs approval, which bean can't ask for yet"
    args = {"city": "Lisbon"}
    answer = ask(mine, "call", plugin="coffee", action="resetMachine", args=args)
    assert refused in answer
    found = ask(mine, "find_actions", plugin="coffee", what="reset")
    assert refused in found and "city" not in found
    unknown = ask(mine, "call", plugin="coffee", action="listmachines")
    assert "no action with that name" in unknown
    assert source.calls == []


@pytest.mark.parametrize(("tool", "args"), TOOLS)
def test_the_shared_login_needs_control(
    ask: Ask, source: FakeSource, tool: str, args: dict[str, object]
) -> None:
    refused = ask({"forgejo": "use"}, tool, plugin="forgejo", **args)
    assert "Connect your own Forgejo login first" in refused
    assert source.calls == []
    allowed = ask({"forgejo": "control"}, tool, plugin="forgejo", **args)
    assert "Connect your own" not in allowed
    # Nobody can have their own login yet, whatever their level.
    assert "Connect your own Mail" in ask(
        {"mail": "control"}, tool, plugin="mail", **args
    )


@pytest.mark.parametrize(("tool", "args"), TOOLS)
def test_an_unavailable_plugin_says_why(
    ask: Ask, tool: str, args: dict[str, object]
) -> None:
    answer = ask({"broken": "use"}, tool, plugin="broken", **args)
    assert "isn't set up on this server: SOME_URL not set" in answer


def test_a_failing_service_is_an_answer_not_a_crash(
    make_deps: Callable[..., AgentDeps],
) -> None:
    access = PluginAccess(
        Plugins([plugin("coffee", FakeSource(error="It is down."))]),
        {"coffee": "use"},
        make_deps().user.id,
    )
    assert "It is down." in asyncio.run(access.find_actions("coffee", "list"))
    assert "It is down." in asyncio.run(access.call("coffee", "listMachines", {}))


def test_logs_leave_out_what_was_asked_and_answered(
    ask: Ask, source: FakeSource, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, "bean_ai_backend")
    mine: dict[str, Level] = {"coffee": "use"}
    args = {"city": "Lisbon"}
    ask(mine, "call", plugin="coffee", action="listMachines", args=args)
    ask(mine, "call", plugin="coffee", action="my diary", args=args)
    ask(mine, "call", plugin="my diary", action="x", args=args)
    ask(mine, "find_actions", plugin="coffee", what="my diary")
    assert "plugin coffee, action listMachines" in caplog.text
    assert not any(t in caplog.text for t in ("Lisbon", "three machines", "diary"))


def test_a_chat_uses_what_this_person_was_given(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, plugins: Plugins
) -> None:
    """Through /api/chat: Alice has the plugin, and Bob asks for it by name."""
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    client.app.state.connections = replace(
        client.app.state.connections, plugins=plugins
    )

    async def work_out(session: AsyncSession, user_id: UUID) -> dict[str, Level]:
        user = await session.get_one(User, user_id)
        return {"coffee": "use"} if user.email == ALICE["X-Forwarded-Email"] else {}

    monkeypatch.setattr("bean_ai_backend.services.access.access.work_out", work_out)
    prompts: list[str] = []
    answers: list[str] = []

    async def model(messages: list[ModelMessage], info: AgentInfo):
        part = messages[-1].parts[-1]
        if isinstance(part, ToolReturnPart):
            answers.append(str(part.content))
            yield "done"
            return
        prompts.append(info.instructions or "")
        args = {"plugin": "coffee", "action": "listMachines", "args": {"city": "x"}}
        yield {0: DeltaToolCall("call", json.dumps(args))}

    with get_agent("bean", model_registry.default).override(
        model=FunctionModel(stream_function=model)
    ):
        for headers in (ALICE, BOB):
            body = {"message": "hi", "agent": "bean"}
            assert client.post("/api/chat", json=body, headers=headers).is_success

    assert "- coffee: All about coffee" in prompts[0]
    assert "coffee:" not in prompts[1]
    assert "three machines" in answers[0]
    assert answers[1] == "There is no plugin with that name. The plugins are: none."


def test_a_short_answer_is_left_alone() -> None:
    assert fit('{"a": "' + "x" * 5000 + '"}') == '{"a": "' + "x" * 5000 + '"}'


def test_a_long_text_stays_whole_to_be_saved() -> None:
    diff = "+ x\n" * 50_000
    assert fit(diff) == diff


def test_long_json_is_cut_and_says_so() -> None:
    text = fit(json.dumps([{"number": n, "title": "x" * 50} for n in range(1_000)]))
    assert len(text) < MAX_ANSWER_CHARS + 200
    assert "Cut off after 8000 of" in text


def test_a_long_list_keeps_every_item() -> None:
    user = {"login": "sam", "bio": "b" * 300, "roles": ["x"]}
    issues = [
        {"number": n, "title": f"Alarm {n}", "body": "long " * 200, "user": user}
        for n in range(20)
    ]
    text = fit(json.dumps(issues))
    shown, _, note = text.rpartition("\n")
    kept = json.loads(shown)
    assert [i["title"] for i in kept] == [f"Alarm {n}" for n in range(20)]
    assert kept[0]["user"] == {"login": "sam"}
    assert note == "[Long texts and nested details were shortened.]"


def test_search_finds_the_right_action() -> None:
    names = {
        "issueCreateIssue": "Create an issue",
        "issueCreateLabel": "Create a label",
        "issueListIssues": "List a repository's issues",
        "repoListPullRequests": "List a repo's pull requests",
        "repoGetRawFile": "Get a file from a repository",
        "repoDelete": "Delete a repository",
    }
    actions = [Action(name, about) for name, about in names.items()]

    def first(what: str) -> str:
        return best(actions, what, {"issueListIssues"}, 3)[0].name

    assert first("create an issue") == "issueCreateIssue"
    assert first("listing issues") == "issueListIssues"
    assert first("open PRs") == "repoListPullRequests"
    assert first("read a file") == "repoGetRawFile"
    assert best(actions, "the weather", set(), 3) == []
    assert best(actions, "", set(), 3) == []
