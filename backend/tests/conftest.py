import asyncio
import glob
import json
import shutil
from collections.abc import Callable, Iterator
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from pydantic_ai import models
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pytest_postgresql import factories
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import create_async_engine

from bean_ai_backend.agents.deps import AgentDeps
from bean_ai_backend.agents.factory import get_agent
from bean_ai_backend.agents.learner import Fact, Facts, learner
from bean_ai_backend.core.config import agents, model_registry, settings
from bean_ai_backend.core.database import make_sessions, open_engine
from bean_ai_backend.core.migrate import migrate
from bean_ai_backend.lib.code_repos import RepoSource
from bean_ai_backend.lib.forgejo import Forgejo
from bean_ai_backend.models.user import User

# Tests never send traces, even with OTEL_EXPORTER_OTLP_ENDPOINT in the shell or backend/.env.
# This runs before any test module imports bean_ai_backend.main, which is where tracing is set up.
settings.otel_exporter_otlp_endpoint = ""
# Tests never reach a real model; anything that tries fails loudly.
models.ALLOW_MODEL_REQUESTS = False

# The identity oauth2-proxy would send. TestClient sends it on every request unless told otherwise.
ALICE = {"X-Forwarded-User": "alice-sub", "X-Forwarded-Email": "alice@example.com"}
BOB = {"X-Forwarded-User": "bob-sub", "X-Forwarded-Email": "bob@example.com"}


def _pg_ctl() -> str:
    """pg_ctl on PATH (Homebrew), else the newest /usr/lib/postgresql/<ver> (Debian/Ubuntu, CI)."""
    found = shutil.which("pg_ctl") or max(
        glob.glob("/usr/lib/postgresql/*/bin/pg_ctl"),
        key=lambda p: int(p.split("/")[4]),
        default=None,
    )
    if found is None:
        # Fail, don't skip: without Postgres most of the suite can't say anything.
        raise RuntimeError(
            "pg_ctl not found: the tests start a throwaway Postgres. "
            "Install it (brew install postgresql@17) or put pg_ctl on PATH."
        )
    return found


def _apply_migrations(
    host: str, port: int, user: str, dbname: str, password: str | None, **_: object
) -> None:
    """Migrate the template database once; each test gets a fresh copy of it."""
    asyncio.run(_migrate(_url(host, port, user, dbname, password)))


async def _migrate(url: str) -> None:
    async with open_engine(url) as engine:
        await migrate(engine)


def _url(host: str, port: int, user: str, dbname: str, password: str | None) -> str:
    """A postgresql:// URL, which both SQLAlchemy and psycopg accept."""
    return URL.create(
        "postgresql",
        username=user,
        password=password or None,
        host=host,
        port=port,
        database=dbname,
    ).render_as_string(hide_password=False)


# A throwaway Postgres for the whole session, and per test a fresh database cloned from the
# migrated template.
postgresql_proc = factories.postgresql_proc(
    executable=_pg_ctl(), load=[_apply_migrations]
)
postgresql = factories.postgresql("postgresql_proc")


@pytest.fixture(autouse=True)
def no_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start every test with no API keys or Forgejo settings (ignoring any local .env) and no cached agents."""
    monkeypatch.setattr(settings, "anthropic_api_key", "")
    monkeypatch.setattr(settings, "open_router_key", "")
    monkeypatch.setattr(settings, "vllm_url", "")
    monkeypatch.setattr(settings, "admin_zitadel_ids", [])
    monkeypatch.setenv("FORGEJO_URL", "")
    monkeypatch.setenv("FORGEJO_TOKEN", "")
    monkeypatch.setenv("FORGEJO_PERMS_TOKEN", "")
    monkeypatch.setenv("VLLM_URL", "")
    monkeypatch.setenv("STORAGE_URL", "")
    monkeypatch.setenv("GRINDER_URL", "")
    monkeypatch.setenv("GRINDER_API_KEY", "")
    monkeypatch.setenv("OIDC_ISSUER", "")
    monkeypatch.setenv("OIDC_AUDIENCE", "")
    monkeypatch.setenv("TEMPORAL_ADDRESS", "")
    get_agent.cache_clear()
    yield
    get_agent.cache_clear()


@pytest.fixture
def make_deps() -> Callable[..., AgentDeps]:
    """AgentDeps for agent-only tests: a fixed user and sessions that never connect (no database)."""
    user = User(
        id=UUID("00000000-0000-0000-0000-00000000a11c"),
        zitadel_sub="alice-sub",
        email="alice@example.com",
        forgejo_username=None,
    )
    sessions = make_sessions(create_async_engine("postgresql+psycopg://"))

    def make(
        repo: RepoSource | None = None,
        *,
        forgejo: Forgejo | None = None,
    ) -> AgentDeps:
        return AgentDeps(
            user=user,
            sessions=sessions,
            repo=repo,
            forgejo=forgejo,
        )

    return make


@pytest.fixture
def database_url(
    postgresql: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> str:
    """This test's own migrated database, also set as settings.database_url (never backend/.env's)."""
    info = postgresql.info
    url = _url(info.host, info.port, info.user, info.dbname, info.password)
    monkeypatch.setattr(settings, "database_url", url)
    return url


@pytest.fixture
def client(database_url: str) -> Iterator[TestClient]:
    """The app with its lifespan run (migrations, engine), logged in as Alice."""
    from bean_ai_backend.main import app

    with TestClient(app, headers=ALICE) as c:
        yield c


def learns(*facts: tuple[str, str]) -> FunctionModel:
    """A learner model that finds these facts, as (quote, fact), in every message."""

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        found = Facts(facts=[Fact(quote=quote, fact=fact) for quote, fact in facts])
        return ModelResponse(parts=[TextPart(found.model_dump_json())])

    return FunctionModel(answer)


@pytest.fixture(autouse=True)
def nothing_to_learn() -> Iterator[None]:
    """Every chat turn ends by looking for facts; by default there are none."""
    with learner.override(model=learns()):
        yield


def compares(unrelated: set[str]) -> FunctionModel:
    """A second look that finds only these old facts unrelated to their replacement."""

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        [asked] = [p for p in messages[0].parts if isinstance(p, UserPromptPart)]
        if not str(asked.content).startswith("Old: "):
            return ModelResponse(parts=[TextPart('{"answer": "no"}')])
        old = str(asked.content).splitlines()[0].removeprefix("Old: ")
        relation = "something_else" if old in unrelated else "makes_it_wrong"
        return ModelResponse(parts=[TextPart(json.dumps({"relation": relation}))])

    return FunctionModel(answer)


async def say_hi(messages: list[ModelMessage], info: AgentInfo):
    yield "hi"


@pytest.fixture
def fake_model(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    with get_agent(agents.default, model_registry.default).override(
        model=FunctionModel(stream_function=say_hi)
    ):
        yield
