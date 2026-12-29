import base64
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from forgejo_fake import BOT_TOKEN, PERMS_TOKEN, FakeForgejo, tarball
from pydantic_ai import Agent
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

from bean_ai_backend.agents.deps import AgentDeps
from bean_ai_backend.agents.errors import AgentUnavailable
from bean_ai_backend.agents.tools.apps import AppPlatform
from bean_ai_backend.agents.tools.engineering import MAX_BYTES
from bean_ai_backend.lib.forgejo import Forgejo
from bean_ai_backend.models.user import User
from bean_ai_backend.services import users as user_service
from bean_ai_backend.services.apps import pull_requests as pull_request_service
from bean_ai_backend.services.apps import requests as app_service

pytestmark = pytest.mark.anyio

SHA = "a" * 40
DANA = User(
    id=uuid4(),
    zitadel_sub="sub-dana",
    email="dana@example.com",
    forgejo_username="dana",
)
RITA = User(
    id=uuid4(),
    zitadel_sub="sub-rita",
    email="rita@example.com",
    forgejo_username="rita",
)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def fake() -> FakeForgejo:
    """apps with: dana in maintainers (write), rita in readers (read); repos coffee, catalog, templates."""
    fake = FakeForgejo()
    fake.teams(
        fake.team(
            2,
            "maintainers",
            "read",
            {"repo.code": "write", "repo.pulls": "write"},
            ["dana"],
        ),
        fake.team(
            3, "readers", "read", {"repo.code": "read", "repo.pulls": "none"}, ["rita"]
        ),
    )
    for name in ("coffee", "catalog"):
        fake.repo(name, sha=SHA)
    for name in ("template-static", "template-dynamic", "template-tanstack"):
        fake.repo(name, template=True)
    return fake


class FakeDb:
    """Stands in for the services modules (bean-users' functions): records calls in the shared log."""

    def __init__(self, log: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
        self.log = log
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        # name -> the exception that function raises.
        self.failing: dict[str, Exception] = {}
        self.row_id = UUID("0123abcd-0000-4000-8000-000000000000")
        for prefix, module in (
            ("app_requests", app_service),
            ("pull_requests", pull_request_service),
        ):
            # The real ones return the inserted row; the tools only use its id.
            monkeypatch.setattr(
                module,
                "record_opening",
                self._fn(f"{prefix}.record_opening", SimpleNamespace(id=self.row_id)),
            )
            monkeypatch.setattr(module, "mark_open", self._fn(f"{prefix}.mark_open"))
            monkeypatch.setattr(
                module, "mark_failed", self._fn(f"{prefix}.mark_failed")
            )
        monkeypatch.setattr(
            user_service,
            "set_forgejo_username",
            self._fn("users.set_forgejo_username"),
        )

    def _fn(self, name: str, result: Any = None):
        async def fn(session: object, *args: Any, **kwargs: Any) -> Any:
            assert session == "session"
            self.log.append(f"db:{name}")
            self.calls.append((name, args, kwargs))
            if name in self.failing:
                raise self.failing[name]
            return result

        return fn

    def called(self, name: str) -> list[tuple[tuple[Any, ...], dict[str, Any]]]:
        return [(args, kwargs) for n, args, kwargs in self.calls if n == name]


class FakeSessions:
    @asynccontextmanager
    async def begin(self) -> AsyncIterator[str]:
        yield "session"


@pytest.fixture
def db(fake: FakeForgejo, monkeypatch: pytest.MonkeyPatch) -> FakeDb:
    return FakeDb(fake.log, monkeypatch)


def deps(fake: FakeForgejo, user: User = DANA) -> AgentDeps:
    return AgentDeps(
        user=user,
        sessions=FakeSessions(),  # type: ignore[arg-type]
        forgejo=Forgejo(bot=fake.client(BOT_TOKEN), perms=fake.client(PERMS_TOKEN)),
    )


async def call(
    fake: FakeForgejo, tool: str, user: User = DANA, **args: Any
) -> ToolReturnPart:
    """Run an agent whose model calls `tool(**args)` once, and return what the tool sent back."""

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if len(messages) == 1:
            return ModelResponse(parts=[ToolCallPart(tool, args)])
        return ModelResponse(parts=[TextPart("done")])

    agent = Agent(
        FunctionModel(model), deps_type=AgentDeps, capabilities=[AppPlatform()]
    )
    result = await agent.run("go", deps=deps(fake, user))
    part = result.all_messages()[2].parts[0]
    assert isinstance(part, ToolReturnPart)
    return part


def refused(part: ToolReturnPart) -> str:
    assert part.outcome != "retried"
    assert isinstance(part.content, str) and part.content.startswith("REFUSED: "), (
        part.content
    )
    return part.content


def retried(part: ToolReturnPart) -> str:
    assert part.outcome == "retried", part.content
    return str(part.content)


# --- the capability ---------------------------------------------------------------------------


async def test_refuses_to_run_without_forgejo_clients() -> None:
    model = TestModel(call_tools=[])
    agent = Agent(model, deps_type=AgentDeps, capabilities=[AppPlatform()])

    with pytest.raises(
        AgentUnavailable, match="FORGEJO_URL, FORGEJO_TOKEN, FORGEJO_PERMS_TOKEN"
    ):
        await agent.run("hi", deps=AgentDeps(user=DANA, sessions=FakeSessions()))  # type: ignore[arg-type]
    assert (
        model.last_model_request_parameters is None
    )  # refused before any model request


async def test_model_sees_the_tools_with_their_docs(fake: FakeForgejo) -> None:
    model = TestModel(call_tools=[])
    agent = Agent(model, deps_type=AgentDeps, capabilities=[AppPlatform()])
    await agent.run("hi", deps=deps(fake))

    tools = {t.name: t for t in model.last_model_request_parameters.function_tools}
    propose = tools["propose_change"]
    assert propose.description.startswith(
        "Commit changes to several files on a new branch"
    )
    assert set(propose.parameters_json_schema["properties"]) == {
        "repo",
        "branch",
        "title",
        "description",
        "files",
    }
    assert tools["request_app"].parameters_json_schema["properties"]["template"][
        "enum"
    ] == [
        "template-static",
        "template-dynamic",
        "template-tanstack",
    ]


# --- who is asking ----------------------------------------------------------------------------


async def test_looks_up_and_saves_the_forgejo_username_by_email(
    fake: FakeForgejo, db: FakeDb
) -> None:
    fake.on(
        "GET", "/orgs/apps/members", [{"login": "dana", "email": "DANA@example.com"}]
    )
    fake.on(
        "GET", "/orgs/apps/repos", [{"name": "coffee", "description": "Brew timer"}]
    )
    user = User(
        id=uuid4(), zitadel_sub="s", email="dana@example.com", forgejo_username=None
    )

    part = await call(fake, "list_apps", user=user)

    assert part.content == "- coffee: Brew timer"
    assert db.called("users.set_forgejo_username") == [((user.id, "dana"), {})]
    [members] = fake.sent("GET", "/orgs/apps/members")
    assert members.headers["Authorization"] == f"token {PERMS_TOKEN}"


async def test_refuses_when_no_member_has_the_email(
    fake: FakeForgejo, db: FakeDb
) -> None:
    fake.on(
        "GET", "/orgs/apps/members", [{"login": "rita", "email": "rita@example.com"}]
    )
    user = User(
        id=uuid4(), zitadel_sub="s", email="dana@example.com", forgejo_username=None
    )

    content = refused(await call(fake, "list_apps", user=user))

    assert "No member of the Forgejo org apps has the email dana@example.com" in content
    assert db.called("users.set_forgejo_username") == []


async def test_refuses_when_another_bean_user_has_the_forgejo_user(
    fake: FakeForgejo, db: FakeDb
) -> None:
    fake.on(
        "GET", "/orgs/apps/members", [{"login": "dana", "email": "dana@example.com"}]
    )
    db.failing["users.set_forgejo_username"] = user_service.ForgejoUsernameTaken("dana")
    user = User(
        id=uuid4(), zitadel_sub="s", email="dana@example.com", forgejo_username=None
    )

    content = refused(await call(fake, "list_apps", user=user))

    assert "already linked to another bean user" in content
    assert fake.sent("GET", "/orgs/apps/repos") == []


# --- reading ----------------------------------------------------------------------------------


async def test_reads_a_file(fake: FakeForgejo, db: FakeDb) -> None:
    fake.file("coffee", "AGENTS.md", b"# rules\n")

    part = await call(fake, "read_file", repo="coffee", path="AGENTS.md")

    assert part.content == "# rules\n"
    # Read at the commit main pointed to, not at the moving branch name.
    [raw] = fake.sent("GET", "/repos/apps/coffee/raw/AGENTS.md")
    assert raw.url.params["ref"] == SHA


async def test_read_file_truncates_like_read_repo_file(
    fake: FakeForgejo, db: FakeDb
) -> None:
    fake.file("coffee", "big.txt", b"x" * (MAX_BYTES + 500))

    part = await call(fake, "read_file", repo="coffee", path="big.txt")

    assert part.content.endswith(
        f"[truncated: file is {MAX_BYTES + 500} bytes, only the first {MAX_BYTES} were read]"
    )


async def test_read_file_retries_on_a_bad_path(fake: FakeForgejo, db: FakeDb) -> None:
    assert "not found" in retried(
        await call(fake, "read_file", repo="coffee", path="nope.txt")
    )
    assert "outside the repository" in retried(
        await call(fake, "read_file", repo="coffee", path="../x")
    )


async def test_refuses_to_read_without_permission(
    fake: FakeForgejo, db: FakeDb
) -> None:
    fake.file("coffee", "AGENTS.md", b"# rules\n")
    stranger = User(
        id=uuid4(), zitadel_sub="s", email="s@example.com", forgejo_username="sam"
    )

    content = refused(
        await call(fake, "read_file", user=stranger, repo="coffee", path="AGENTS.md")
    )

    assert (
        "doesn't have the access this needs on apps/coffee: repo.code: read" in content
    )
    assert fake.sent("GET", "/repos/apps/coffee/raw/AGENTS.md") == []
    assert (
        fake.sent("GET", "/repos/apps/coffee") == []
    )  # asked before touching the repo


async def test_refuses_when_forgejo_is_unreachable(
    fake: FakeForgejo, db: FakeDb
) -> None:
    fake.on("GET", "/orgs/apps/teams", {"message": "bad gateway"}, status=502)

    content = refused(await call(fake, "read_file", repo="coffee", path="AGENTS.md"))

    assert "Forgejo didn't answer" in content


async def test_lists_files_under_a_path(fake: FakeForgejo, db: FakeDb) -> None:
    fake.on(
        "GET",
        f"/repos/apps/coffee/git/trees/{SHA}",
        {
            "tree": [
                {"path": "app", "type": "tree", "size": 0},
                {"path": "app/main.py", "type": "blob", "size": 120},
                {"path": "Dockerfile", "type": "blob", "size": 400},
            ],
            "total_count": 3,
        },
    )

    part = await call(fake, "list_files", repo="coffee", path="app")

    assert (
        part.content
        == f"apps/coffee at main ({SHA[:12]}): 1 files under app/\napp/main.py  (120 bytes)"
    )


async def test_searches_file_contents(fake: FakeForgejo, db: FakeDb) -> None:
    fake.on(
        "GET",
        f"/repos/apps/coffee/archive/{SHA}.tar.gz",
        content=tarball(
            "coffee",
            {
                "app/main.py": b"import x\n@app.get('/healthz')\n",
                "README.md": b"Check /HealthZ first\n",
                "logo.png": b"\x89PNG\0\0healthz",
            },
        ),
    )

    part = await call(fake, "search_files", repo="coffee", query="healthz")

    assert part.content.splitlines()[1:] == [
        "app/main.py:2: @app.get('/healthz')",
        "README.md:1: Check /HealthZ first",
    ]


async def test_lists_only_the_apps_the_user_can_read(
    fake: FakeForgejo, db: FakeDb
) -> None:
    fake.teams(
        fake.team(
            7,
            "coffee-only",
            "read",
            {"repo.code": "read"},
            ["cora"],
            includes_all=False,
            repos=["coffee"],
        ),
    )
    fake.on(
        "GET",
        "/orgs/apps/repos",
        [
            {"name": "coffee", "description": "Brew timer"},
            {"name": "menu", "description": "Menu board", "empty": True},
        ],
    )
    cora = User(
        id=uuid4(), zitadel_sub="s", email="c@example.com", forgejo_username="cora"
    )

    part = await call(fake, "list_apps", user=cora)

    assert part.content == "- coffee: Brew timer"


# --- request_app ------------------------------------------------------------------------------


def catalog_pr(fake: FakeForgejo, status: int = 201) -> None:
    fake.on(
        "POST",
        "/repos/apps/catalog/contents",
        {"commit": {"sha": "c" * 40}},
        status=201,
    )
    fake.on(
        "POST",
        "/repos/apps/catalog/pulls",
        {"number": 7, "html_url": "https://forgejo.test/apps/catalog/pulls/7"}
        if status == 201
        else {"message": "nope"},
        status=status,
    )


async def test_request_app_opens_a_catalog_pr(fake: FakeForgejo, db: FakeDb) -> None:
    catalog_pr(fake)

    part = await call(
        fake,
        "request_app",
        name="coffee-timer",
        template="template-tanstack",
        description="Brew timer  for the bar",
    )

    assert (
        "Opened PR #7 on apps/catalog: https://forgejo.test/apps/catalog/pulls/7"
        in part.content
    )
    assert "a maintainer has to merge it" in part.content
    body = fake.body("POST", "/repos/apps/catalog/contents")
    assert (
        body["branch"] == "main"
        and body["new_branch"] == "bean/request-coffee-timer-0123abcd"
    )
    [file] = body["files"]
    assert file["operation"] == "create" and file["path"] == "apps/coffee-timer.json"
    assert json.loads(base64.b64decode(file["content"])) == {
        "name": "coffee-timer",
        "template": "template-tanstack",
        "description": "Brew timer for the bar",
        "requested_by": "dana (via bean)",
    }
    assert (
        fake.body("POST", "/repos/apps/catalog/pulls")["head"]
        == "bean/request-coffee-timer-0123abcd"
    )
    # Recorded before the first write, marked open after the PR.
    writes = [e for e in fake.log if e.startswith(("db:", "POST"))]
    assert writes == [
        "db:app_requests.record_opening",
        "POST /repos/apps/catalog/contents",
        "POST /repos/apps/catalog/pulls",
        "db:app_requests.mark_open",
    ]
    assert db.called("app_requests.mark_open") == [
        (
            (db.row_id,),
            {"pr_number": 7, "pr_url": "https://forgejo.test/apps/catalog/pulls/7"},
        )
    ]


@pytest.mark.parametrize(
    ("name", "why"),
    [
        ("Coffee", "isn't a valid app name"),
        ("bean", "reserved"),
        ("template-x", "reserved"),
    ],
)
async def test_request_app_retries_on_a_bad_name(
    fake: FakeForgejo, db: FakeDb, name: str, why: str
) -> None:
    part = await call(
        fake, "request_app", name=name, template="template-static", description="x"
    )

    assert why in retried(part)
    assert fake.requests == []


async def test_request_app_retries_when_the_app_exists(
    fake: FakeForgejo, db: FakeDb
) -> None:
    part = await call(
        fake, "request_app", name="coffee", template="template-static", description="x"
    )

    assert "apps/coffee exists already" in retried(part)
    assert db.calls == []


async def test_request_app_deletes_the_branch_when_the_pr_fails(
    fake: FakeForgejo, db: FakeDb
) -> None:
    catalog_pr(fake, status=403)
    fake.on(
        "DELETE", "/repos/apps/catalog/branches/bean/request-menu-0123abcd", status=204
    )

    content = refused(
        await call(
            fake,
            "request_app",
            name="menu",
            template="template-static",
            description="Menu",
        )
    )

    assert "opening the PR failed" in content
    assert "The branch bean/request-menu-0123abcd was deleted again." in content
    [(args, kwargs)] = db.called("app_requests.mark_failed")
    assert args == (db.row_id,) and "HTTP 403" in kwargs["error"]
    assert db.called("app_requests.mark_open") == []


async def test_request_app_opens_nothing_if_it_cant_record(
    fake: FakeForgejo, db: FakeDb
) -> None:
    catalog_pr(fake)
    db.failing["app_requests.record_opening"] = RuntimeError("database is down")

    content = refused(
        await call(
            fake,
            "request_app",
            name="menu",
            template="template-static",
            description="Menu",
        )
    )

    assert "opened nothing" in content
    assert fake.sent("POST", "/repos/apps/catalog/contents") == []


async def test_request_app_retries_when_bean_already_has_a_request_for_the_name(
    fake: FakeForgejo, db: FakeDb
) -> None:
    catalog_pr(fake)
    db.failing["app_requests.record_opening"] = app_service.AppNameTaken("menu")

    content = retried(
        await call(
            fake,
            "request_app",
            name="menu",
            template="template-static",
            description="Menu",
        )
    )

    assert "already asked bean for an app called menu" in content
    assert fake.sent("POST", "/repos/apps/catalog/contents") == []


async def test_request_app_needs_write_on_the_catalog(
    fake: FakeForgejo, db: FakeDb
) -> None:
    content = refused(
        await call(
            fake,
            "request_app",
            user=RITA,
            name="menu",
            template="template-static",
            description="M",
        )
    )

    assert "apps/catalog: repo.code: write (you have read)" in content
    assert db.calls == []


# --- propose_change ---------------------------------------------------------------------------


def change_pr(fake: FakeForgejo, contents_status: int = 201) -> None:
    fake.on(
        "POST",
        "/repos/apps/coffee/contents",
        {"commit": {"sha": "c" * 40}}
        if contents_status == 201
        else {"message": "branch exists"},
        status=contents_status,
    )
    fake.on(
        "POST",
        "/repos/apps/coffee/pulls",
        {"number": 3, "html_url": "https://forgejo.test/apps/coffee/pulls/3"},
        status=201,
    )


async def test_propose_change_commits_every_file_once_and_opens_a_pr(
    fake: FakeForgejo, db: FakeDb
) -> None:
    change_pr(fake)
    fake.file("coffee", "app/main.py", b"old\n", sha="s-main")
    fake.file("coffee", "old.txt", b"bye\n", sha="s-old")

    part = await call(
        fake,
        "propose_change",
        repo="coffee",
        branch="bean/add-notes",
        title="Add notes",
        description="Adds a notes page.",
        files=[
            {"path": "app/main.py", "content": "new\n"},
            {"path": "app/notes.py", "content": "notes\n"},
            {"path": "old.txt", "content": None},
        ],
    )

    assert (
        "Opened PR #3 on apps/coffee: https://forgejo.test/apps/coffee/pulls/3"
        in part.content
    )
    assert "It isn't merged or deployed" in part.content
    body = fake.body("POST", "/repos/apps/coffee/contents")
    assert (body["branch"], body["new_branch"]) == ("main", "bean/add-notes")
    assert [(f["operation"], f["path"], f.get("sha")) for f in body["files"]] == [
        ("update", "app/main.py", "s-main"),
        ("create", "app/notes.py", None),
        ("delete", "old.txt", "s-old"),
    ]
    pr = fake.body("POST", "/repos/apps/coffee/pulls")
    assert (pr["base"], pr["head"], pr["title"]) == (
        "main",
        "bean/add-notes",
        "Add notes",
    )
    assert db.called("pull_requests.record_opening") == [
        (
            (),
            {
                "user_id": DANA.id,
                "repo_owner": "apps",
                "repo_name": "coffee",
                "head_branch": "bean/add-notes",
                "base_branch": "main",
            },
        )
    ]
    assert db.called("pull_requests.mark_open") == [
        (
            (db.row_id,),
            {"pr_number": 3, "pr_url": "https://forgejo.test/apps/coffee/pulls/3"},
        )
    ]


def propose(**overrides: Any) -> dict[str, Any]:
    return {
        "repo": "coffee",
        "branch": "bean/x",
        "title": "T",
        "description": "D",
        "files": [{"path": "a.txt", "content": "a"}],
        **overrides,
    }


@pytest.mark.parametrize(
    "branch", ["main", "feature/x", "bean/", "bean/Upper", "bean/a..b"]
)
async def test_propose_change_only_creates_bean_branches(
    fake: FakeForgejo, db: FakeDb, branch: str
) -> None:
    assert "isn't allowed" in retried(
        await call(fake, "propose_change", **propose(branch=branch))
    )
    assert fake.requests == []


@pytest.mark.parametrize(
    ("overrides", "why"),
    [
        ({"repo": "catalog"}, "request_app asks for new apps"),
        ({"repo": "template-dynamic"}, "doesn't change the templates"),
        (
            {"files": [{"path": ".forgejo/workflows/ci.yml", "content": "x"}]},
            "CI workflows",
        ),
        (
            {"files": [{"path": ".github/workflows/ci.yml", "content": "x"}]},
            "CI workflows",
        ),
        ({"files": [{"path": ".forgejo/template", "content": "x"}]}, "Forgejo config"),
    ],
)
async def test_propose_change_refuses_what_bean_never_writes(
    fake: FakeForgejo, db: FakeDb, overrides: dict[str, Any], why: str
) -> None:
    assert why in refused(await call(fake, "propose_change", **propose(**overrides)))
    assert fake.requests == []


async def test_propose_change_needs_write(fake: FakeForgejo, db: FakeDb) -> None:
    content = refused(await call(fake, "propose_change", user=RITA, **propose()))

    assert "repo.code: write (you have read)" in content
    assert db.calls == []
    assert fake.sent("POST", "/repos/apps/coffee/contents") == []


async def test_propose_change_retries_when_the_branch_exists(
    fake: FakeForgejo, db: FakeDb
) -> None:
    change_pr(fake, contents_status=422)

    content = retried(await call(fake, "propose_change", **propose()))

    assert "pick a new bean/ branch name" in content
    assert [
        kwargs["error"] for _, kwargs in db.called("pull_requests.mark_failed")
    ] == ["POST /repos/apps/coffee/contents: HTTP 422: branch exists"]
    assert fake.sent("POST", "/repos/apps/coffee/pulls") == []


async def test_propose_change_says_when_the_commit_may_exist(
    fake: FakeForgejo, db: FakeDb
) -> None:
    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    fake.on("POST", "/repos/apps/coffee/contents", handler=timeout)

    content = refused(await call(fake, "propose_change", **propose()))

    assert "may or may not exist now" in content
    assert len(db.called("pull_requests.mark_failed")) == 1


async def test_a_write_looks_the_username_up_once(
    fake: FakeForgejo, db: FakeDb
) -> None:
    fake.on(
        "GET", "/orgs/apps/members", [{"login": "dana", "email": "dana@example.com"}]
    )
    change_pr(fake)
    user = User(
        id=uuid4(), zitadel_sub="s", email="dana@example.com", forgejo_username=None
    )

    await call(fake, "propose_change", user=user, **propose())

    assert len(fake.sent("GET", "/orgs/apps/members")) == 1
    assert len(db.called("users.set_forgejo_username")) == 1
