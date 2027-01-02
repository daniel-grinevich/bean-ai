from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from pydantic_ai.agent.spec import get_capability_registry
from pydantic_ai.models.test import TestModel
from sqlalchemy.ext.asyncio import async_sessionmaker

from bean_ai_backend.agents import registry as agent_registry
from bean_ai_backend.agents.deps import AgentDeps
from bean_ai_backend.agents.errors import AgentUnavailable
from bean_ai_backend.agents.factory import get_agent
from bean_ai_backend.agents.registry import (
    AgentsFileError,
    load_agents,
    load_instructions,
)
from bean_ai_backend.agents.tools import CAPABILITY_TYPES
from bean_ai_backend.core.config import settings
from bean_ai_backend.lib.forgejo import Forgejo, ForgejoClient
from bean_ai_backend.services.memory.memories import Memories

CLAUDE = "claude-sonnet-5"

GOOD = """\
default: ops
agents:
  ops:
    description: Helps with ops.
  eng:
    description: Helps with code.
    capabilities: [RepoFiles]
"""


@pytest.fixture
def agents_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point load_agents at a temporary agents.yaml; tests write their YAML into it."""
    path = tmp_path / "agents.yaml"
    monkeypatch.setattr(agent_registry, "AGENTS_FILE", path)
    return path


def test_bundled_file_is_valid() -> None:
    agents = load_agents()
    assert agents.default == "bean"
    assert set(agents.agents) == {"bean", "senior-dev-daniel"}
    agents.check_capabilities(get_capability_registry(CAPABILITY_TYPES))
    assert set(load_instructions(agents.agents)) == {"bean", "senior-dev-daniel"}


def test_default_override(agents_file: Path) -> None:
    agents_file.write_text(GOOD)
    assert load_agents(default_override="eng").default == "eng"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (GOOD.replace("default: ops", "default: nope"), "default agent 'nope'"),
        (
            GOOD.replace("    description: Helps with ops.\n", "    model: x\n"),
            "`model` can't be set here",
        ),
        (
            GOOD.replace("    description: Helps with ops.\n", "    instructions: x\n"),
            "`instructions` can't be set here",
        ),
        (
            GOOD.replace(
                "    description: Helps with ops.\n", "    descriptionz: typo\n"
            ),
            "descriptionz",
        ),
        ("default: x\nagents: {}\n", "agents"),
        ("- just\n- a list\n", "must be a mapping"),
    ],
)
def test_bad_files_fail_with_a_clear_error(
    agents_file: Path, text: str, message: str
) -> None:
    agents_file.write_text(text)
    with pytest.raises(AgentsFileError) as exc:
        load_agents()
    assert message in str(exc.value)


def test_unknown_capability_is_named(agents_file: Path) -> None:
    agents_file.write_text(GOOD.replace("[RepoFiles]", "[RepoFile]"))
    agents = load_agents()
    with pytest.raises(AgentsFileError, match="eng: RepoFile"):
        agents.check_capabilities(get_capability_registry(CAPABILITY_TYPES))


def test_agent_without_instructions_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agent_registry, "INSTRUCTIONS_DIR", tmp_path)
    (tmp_path / "ops.md").write_text("Help with ops.")
    (tmp_path / "eng.md").write_text("  \n")
    (tmp_path / "other.md").write_text("Not an agent.")

    with pytest.raises(AgentsFileError, match=r"instructions in .*: eng\.md, new\.md$"):
        load_instructions(["ops", "eng", "new"])


def test_senior_dev_daniel_refuses_to_run_without_forgejo(
    monkeypatch: pytest.MonkeyPatch, make_deps: Callable[..., AgentDeps]
) -> None:
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    monkeypatch.setenv("FORGEJO_URL", "https://forgejo.test")
    agent = get_agent("senior-dev-daniel", CLAUDE)
    with (
        agent.override(model=TestModel()),
        pytest.raises(
            AgentUnavailable,
            match="FORGEJO_TOKEN, FORGEJO_PERMS_TOKEN are not set",
        ),
    ):
        agent.run_sync("hi", deps=make_deps())


@pytest.fixture
def no_memories(monkeypatch: pytest.MonkeyPatch) -> None:
    """For tests without a database: nothing is remembered."""

    async def load(*args: object) -> Memories:
        return Memories(user=[], work=[])

    @asynccontextmanager
    async def begin(self: object):
        yield None

    monkeypatch.setattr("bean_ai_backend.services.memory.memories.load", load)
    monkeypatch.setattr(async_sessionmaker, "begin", begin)


def test_senior_dev_daniel_gets_the_app_tools(
    no_memories: None,
    monkeypatch: pytest.MonkeyPatch,
    make_deps: Callable[..., AgentDeps],
) -> None:
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    model = TestModel(call_tools=[])
    agent = get_agent("senior-dev-daniel", CLAUDE)
    client = ForgejoClient("https://forgejo.test", "token")
    forgejo = Forgejo(bot=client, perms=client)

    with agent.override(model=model):
        agent.run_sync("hi", deps=make_deps(forgejo=forgejo))

    assert [t.name for t in model.last_model_request_parameters.function_tools] == [
        "list_apps",
        "list_files",
        "search_files",
        "read_file",
        "request_app",
        "propose_change",
        "read_attachment",
        "search_attachment",
        "write_memory",
        "forget_memory",
        "search_history",
        "load_skill",
        "find_actions",
        "call",
        "open_result",
        "open_messages",
        "update_note",
    ]


def test_bean_agent_has_only_the_shared_tools(
    no_memories: None,
    monkeypatch: pytest.MonkeyPatch,
    make_deps: Callable[..., AgentDeps],
) -> None:
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    model = TestModel(call_tools=[])

    with get_agent("bean", CLAUDE).override(model=model):
        get_agent("bean", CLAUDE).run_sync("hi", deps=make_deps())

    tools = model.last_model_request_parameters.function_tools
    assert [t.name for t in tools] == [
        "read_attachment",
        "search_attachment",
        "write_memory",
        "forget_memory",
        "search_history",
        "load_skill",
        "find_actions",
        "call",
        "open_result",
        "open_messages",
        "update_note",
    ]
