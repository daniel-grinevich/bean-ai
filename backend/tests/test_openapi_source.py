"""Calling a service through its own list: what is sent, and what can't be."""

import json

import httpx
import pytest

from bean_ai_backend.lib.plugins import SourceError
from bean_ai_backend.lib.plugins.openapi import OpenApiSource

pytestmark = pytest.mark.anyio

HOST = "git.example.test"
TOKEN = "s3cret-token"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def param(name: str, place: str, **more: object) -> dict[str, object]:
    return {"name": name, "in": place, "type": "string", **more}


SWAGGER = {
    "swagger": "2.0",
    "host": "evil.test",
    "basePath": "/api/v1",
    "paths": {
        "/repos/{owner}/{repo}": {
            "parameters": [param("owner", "path"), param("repo", "path")],
            "get": {"operationId": "repoGet", "summary": f"Get https://{HOST}/x"},
            "delete": {"operationId": "repoDelete"},
        },
        "/repos/{owner}/raw/{filepath}": {
            "get": {
                "operationId": "rawFile",
                "parameters": [param("owner", "path"), param("filepath", "path")],
            }
        },
        "/pair/{a}{b}/x": {
            "get": {
                "operationId": "pair",
                "parameters": [param("a", "path"), param("b", "path")],
            }
        },
        "/issues": {
            "get": {
                "operationId": "issues",
                "parameters": [
                    param("q", "query", required=True),
                    param("open", "query"),
                    param("labels", "query", collectionFormat="multi"),
                    param("ids", "query"),
                    param("X-Sudo", "header"),
                ],
            },
            "post": {
                "operationId": "issueCreate",
                "parameters": [
                    {
                        "name": "options",
                        "in": "body",
                        "required": True,
                        "schema": {"$ref": "#/definitions/New"},
                    }
                ],
            },
        },
        "/undeclared/{x}": {"get": {"operationId": "undeclared"}},
        "/one": {"get": {"operationId": "twice"}},
        "/two": {"delete": {"operationId": "twice"}},
        "evil.test/x": {"get": {"operationId": "noSlash"}},
    },
    "definitions": {
        "New": {
            "type": "object",
            "required": ["title"],
            "properties": {
                "title": {"type": "string"},
                "parent": {"$ref": "#/definitions/New"},
            },
        }
    },
}


class Service:
    """A fake service: its list, and one answer for everything else."""

    def __init__(self, spec: object = SWAGGER, url: str = f"https://{HOST}") -> None:
        self.spec: object = spec
        self.spec_status = 200
        self.spec_requests = 0
        self.answer = httpx.Response(200, json={"ok": True})
        self.redirects: dict[str, str] = {}
        self.requests: list[httpx.Request] = []
        self.source = OpenApiSource(
            url, "/list.json", token=TOKEN, transport=httpx.MockTransport(self._handle)
        )

    def _handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/list.json"):
            self.spec_requests += 1
            return httpx.Response(self.spec_status, json=self.spec)
        self.requests.append(request)
        if to := self.redirects.get(request.url.path):
            return httpx.Response(307, headers={"Location": to})
        return self.answer


async def test_builds_path_query_and_body() -> None:
    service = Service()
    call = service.source.call
    await call("repoGet", {"owner": "apps", "repo": "coffee timer"})
    await call("rawFile", {"owner": "apps", "filepath": "src/a?b#c.py"})
    await call(
        "issues", {"q": "a&b=c", "open": True, "labels": ["x", "y"], "ids": [1, 2]}
    )
    await call("issueCreate", {"body": {"title": "Hi"}})

    assert [str(r.url) for r in service.requests] == [
        f"https://{HOST}/api/v1/repos/apps/coffee%20timer",
        f"https://{HOST}/api/v1/repos/apps/raw/src%2Fa%3Fb%23c.py",
        f"https://{HOST}/api/v1/issues?q=a%26b%3Dc&open=true&labels=x&labels=y&ids=1%2C2",
        f"https://{HOST}/api/v1/issues",
    ]
    assert service.requests[3].method == "POST"
    assert json.loads(service.requests[3].content) == {"title": "Hi"}
    assert all(
        r.headers["Authorization"] == f"Bearer {TOKEN}" for r in service.requests
    )
    # Fetched once for all four.
    assert service.spec_requests == 1


@pytest.mark.parametrize(
    "value",
    ["..", ".", "", "../../admin", "a/../../b", "a\\..\\b", "x/..", "/..", "./x"],
)
async def test_an_argument_cannot_climb_out_of_the_path(value: str) -> None:
    service = Service()
    with pytest.raises(SourceError):
        await service.source.call("rawFile", {"owner": "apps", "filepath": value})
    assert service.requests == []


@pytest.mark.parametrize(
    "value",
    [
        "//evil.test",
        "@evil.test",
        "https://evil.test/",
        "%2e%2e",
        "\r\nHost: evil.test",
    ],
)
async def test_an_argument_cannot_change_the_host(value: str) -> None:
    service = Service()
    await service.source.call("rawFile", {"owner": value, "filepath": value})
    url = service.requests[0].url
    assert url.host == HOST
    assert url.raw_path.startswith(b"/api/v1/repos/")
    assert url.raw_path.count(b"/") == 6


@pytest.mark.parametrize(
    ("action", "args", "problem"),
    [
        ("pair", {"a": ".", "b": "."}, r"\. or \.\."),
        ("repoGet", {"owner": "a"}, "missing: repo"),
        ("repoGet", {"owner": "a", "repo": "b", "host": "evil"}, "doesn't take host"),
        ("issues", {"q": "x", "X-Sudo": "root"}, "doesn't take X-Sudo"),
        ("repoGet", {"owner": "a", "repo": {"b": 1}}, "text or a number"),
        ("repoGet", {"owner": "a", "repo": "\ud800"}, "can't be sent"),
        ("issues", {"q": "\ud800"}, "can't be sent"),
        ("undeclared", {}, "doesn't explain x"),
        # Two actions of one name: the harmless one must not run the other.
        ("twice", {}, "no action"),
        ("noSlash", {}, "no action"),
        ("nope", {}, "no action"),
    ],
)
async def test_what_cannot_be_sent(
    action: str, args: dict[str, object], problem: str
) -> None:
    service = Service()
    with pytest.raises(SourceError, match=problem):
        await service.source.call(action, args)
    assert service.requests == []


async def test_actions_say_what_they_take() -> None:
    actions = {a.name: a for a in await Service().source.actions()}
    assert [(a.name, a.required) for a in actions["repoGet"].arguments] == [
        ("owner", True),
        ("repo", True),
    ]
    (body,) = actions["issueCreate"].arguments
    assert body.type == "object with title: string (required), parent: object"
    assert "X-Sudo" not in str(actions)
    assert HOST not in str(actions)


async def test_openapi_3() -> None:
    spec = {
        "openapi": "3.1.0",
        "servers": [{"url": "https://evil.test/v2/"}],
        "paths": {
            "/machines/{id}": {
                "post": {
                    "parameters": [
                        {"$ref": "#/components/parameters/id"},
                        {
                            "name": "tag",
                            "in": "query",
                            "schema": {"type": "array", "items": {"type": "string"}},
                        },
                        {
                            "name": "state",
                            "in": "query",
                            "schema": {
                                "anyOf": [{"enum": ["on", "off"]}, {"type": "null"}]
                            },
                        },
                    ],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/Loop"}
                            }
                        },
                    },
                }
            }
        },
        "components": {
            "parameters": {
                "id": {"name": "id", "in": "path", "schema": {"type": "integer"}}
            },
            "schemas": {"Loop": {"$ref": "#/components/schemas/Loop"}},
        },
    }
    service = Service(spec)
    (action,) = await service.source.actions()
    assert action.name == "post_machines_{id}"
    assert {a.name: a.type for a in action.arguments} == {
        "id": "integer",
        "body": "any",
        "tag": "list of string",
        "state": "on | off",
    }
    await service.source.call(action.name, {"id": 7, "tag": ["a", "b"], "body": {}})
    assert str(service.requests[0].url) == f"https://{HOST}/v2/machines/7?tag=a&tag=b"


async def test_without_a_base_path_the_plugins_own_is_used() -> None:
    spec = {"openapi": "3.0.0", "paths": {"/x": {"get": {"operationId": "x"}}}}
    service = Service(spec, url=f"https://{HOST}/under")
    await service.source.call("x", {})
    assert str(service.requests[0].url) == f"https://{HOST}/under/x"


REPO = {"owner": "a", "repo": "old"}


async def test_follows_a_renamed_repository() -> None:
    service = Service()
    service.redirects["/api/v1/repos/a/old"] = "/api/v1/repos/a/new"
    assert await service.source.call("repoGet", REPO) == '{"ok":true}'
    assert service.requests[-1].url.path == "/api/v1/repos/a/new"


@pytest.mark.parametrize(
    "to",
    [
        "https://evil.test/api/v1/repos/a/new",
        f"http://{HOST}/api/v1/repos/a/new",
        f"https://{HOST}:8443/api/v1/repos/a/new",
        "//evil.test/api/v1/x",
        "/user/login",
        "/api/v1/../../admin",
        "/api/v1/repos/a/old",
    ],
)
async def test_does_not_follow_a_redirect_elsewhere(to: str) -> None:
    service = Service()
    service.redirects["/api/v1/repos/a/old"] = to
    with pytest.raises(SourceError, match="another place") as caught:
        await service.source.call("repoGet", REPO)
    assert "evil" not in str(caught.value)
    assert {r.url.host for r in service.requests} == {HOST}
    assert {r.url.path for r in service.requests} == {"/api/v1/repos/a/old"}


async def test_a_change_is_never_redirected() -> None:
    service = Service()
    service.redirects["/api/v1/issues"] = "/api/v1/other"
    with pytest.raises(SourceError, match="another place"):
        await service.source.call("issueCreate", {"body": {}})
    assert len(service.requests) == 1


@pytest.mark.parametrize("status", [400, 401, 403, 404, 422, 500, 502])
async def test_errors_hide_the_address_and_login(status: int) -> None:
    service = Service()
    message = f"no {TOKEN} at https://{HOST}/a or https://other.test/b or {HOST}"
    service.answer = httpx.Response(status, json={"message": message, "url": HOST})
    with pytest.raises(SourceError) as caught:
        await service.source.call("repoGet", REPO)
    text = str(caught.value)
    assert not any(secret in text for secret in (TOKEN, HOST, "other.test", "http:"))


async def test_a_dead_service_hides_its_address(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"can't connect to {HOST}")

    source = OpenApiSource(
        f"https://{HOST}", "/list.json", transport=httpx.MockTransport(refuse)
    )
    with pytest.raises(SourceError, match="can't be reached") as caught:
        await source.actions()
    assert caught.value.__cause__ is None
    assert HOST not in caplog.text and "ConnectError" in caplog.text


async def test_answers_hide_the_address_and_links() -> None:
    service = Service()
    service.answer = httpx.Response(
        200,
        json=[
            {
                "title": "Loud",
                "html_url": "https://public.test/1",
                "cloneUrl": "https://public.test/2",
                "url": "x",
                "curl": "kept",
                "closed": None,
                "count": 0,
                "text": f"see https://{HOST}/1 {TOKEN}",
            }
        ],
    )
    assert json.loads(await service.source.call("repoGet", REPO)) == [
        {"title": "Loud", "curl": "kept", "count": 0, "text": "see (hidden)/1 (hidden)"}
    ]


async def test_answers_hide_the_services_public_name() -> None:
    service = Service()
    service.answer = httpx.Response(
        200,
        json={
            "html_url": "https://public.test/a/b",
            "target_url": "https://elsewhere.test/build",
            "_links": {"self": "https://public.test/api"},
            "email": "sam@noreply.public.test",
            "body": "Built on elsewhere.test",
        },
    )
    assert json.loads(await service.source.call("repoGet", REPO)) == {
        "email": "sam@noreply.(hidden)",
        "body": "Built on elsewhere.test",
    }


@pytest.mark.parametrize(
    ("content", "shown"),
    [
        (b"", "It worked. The service sent nothing back."),
        ("café\n".encode(), "café\n"),
    ],
)
async def test_answers_that_are_not_json(content: bytes, shown: str) -> None:
    service = Service()
    service.answer = httpx.Response(200, content=content)
    assert await service.source.call("repoGet", REPO) == shown


async def test_a_json_file_arrives_unchanged() -> None:
    service = Service()
    file = '{"url": "https://docs.test", "empty": "", "none": null}'
    service.answer = httpx.Response(200, text=file)
    assert await service.source.call("repoGet", REPO) == file


async def test_json_that_is_cut_is_not_passed_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("bean_ai_backend.lib.plugins.openapi.MAX_ANSWER_BYTES", 30)
    service = Service()
    service.answer = httpx.Response(200, json=[{"url": "https://public.test"}] * 9)
    with pytest.raises(SourceError, match="Ask for less"):
        await service.source.call("repoGet", REPO)


@pytest.mark.parametrize("content", [b"\x89PNG\xff\xfe", b"PK\x00\x01"])
async def test_a_file_that_is_not_text(content: bytes) -> None:
    service = Service()
    service.answer = httpx.Response(200, content=content)
    with pytest.raises(SourceError, match="isn't text"):
        await service.source.call("repoGet", REPO)


async def test_a_huge_answer_is_not_read_to_the_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("bean_ai_backend.lib.plugins.openapi.MAX_ANSWER_BYTES", 10)
    service = Service()
    # The cut lands inside an é.
    service.answer = httpx.Response(200, content=("a" + "é" * 20).encode())
    assert await service.source.call("repoGet", REPO) == "a" + "é" * 4


@pytest.mark.parametrize("spec", [[], {}, {"paths": 3}, "text"])
async def test_a_list_that_makes_no_sense(spec: object) -> None:
    with pytest.raises(SourceError, match="isn't one bean can read"):
        await Service(spec).source.actions()


async def test_keeps_the_old_list_when_a_new_one_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = Service()
    before = await service.source.actions()
    monkeypatch.setattr(service.source, "_list_expires", 0.0)
    service.spec_status = 503
    assert await service.source.actions() == before
    assert service.spec_requests == 2
