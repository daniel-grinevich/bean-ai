"""A fake Forgejo for tests: canned responses per (method, path), served through httpx.MockTransport."""

import base64
import io
import json
import tarfile
from collections.abc import Callable
from typing import Any

import httpx

from bean_ai_backend.lib.forgejo import ForgejoClient

URL = "https://forgejo.test"
BOT_TOKEN = "bot-token"
PERMS_TOKEN = "perms-token"

Handler = Callable[[httpx.Request], httpx.Response]


class FakeForgejo:
    def __init__(self, log: list[str] | None = None) -> None:
        self.routes: dict[tuple[str, str], Handler] = {}
        self.requests: list[httpx.Request] = []
        # Shared with the fake database functions, to check what happened in which order.
        self.log = log if log is not None else []

    def on(
        self,
        method: str,
        path: str,
        json_body: Any = None,
        *,
        status: int = 200,
        content: bytes | None = None,
        handler: Handler | None = None,
    ) -> None:
        """Answer `method /api/v1<path>`. Unrouted requests get a 404, like Forgejo."""

        def respond(request: httpx.Request) -> httpx.Response:
            if content is not None:
                return httpx.Response(status, content=content)
            return httpx.Response(status, json=json_body)

        self.routes[(method, f"/api/v1{path}")] = handler or respond

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        self.log.append(f"{request.method} {request.url.path.removeprefix('/api/v1')}")
        route = self.routes.get((request.method, request.url.path))
        if route is None:
            return httpx.Response(
                404, json={"message": "The target couldn't be found."}
            )
        return route(request)

    def client(self, token: str = BOT_TOKEN) -> ForgejoClient:
        return ForgejoClient(URL, token, transport=httpx.MockTransport(self._handle))

    def sent(self, method: str, path: str) -> list[httpx.Request]:
        return [
            r
            for r in self.requests
            if r.method == method and r.url.path == f"/api/v1{path}"
        ]

    def body(self, method: str, path: str) -> Any:
        [request] = self.sent(method, path)
        return json.loads(request.content)

    # --- canned platform state ---------------------------------------------------------------

    def team(
        self,
        team_id: int,
        name: str,
        permission: str,
        units: dict[str, str],
        members: list[str],
        *,
        includes_all: bool = True,
        repos: list[str] = (),  # type: ignore[assignment]
    ) -> dict[str, Any]:
        for member in members:
            self.on("GET", f"/teams/{team_id}/members/{member}", {"login": member})
        for repo in repos:
            self.on("GET", f"/teams/{team_id}/repos/apps/{repo}", {"name": repo})
        return {
            "id": team_id,
            "name": name,
            "permission": permission,
            "includes_all_repositories": includes_all,
            "units_map": units,
        }

    def teams(self, *teams: dict[str, Any]) -> None:
        self.on("GET", "/orgs/apps/teams", list(teams))

    def repo(
        self,
        name: str,
        *,
        sha: str = "a" * 40,
        template: bool = False,
        empty: bool = False,
        archived: bool = False,
        description: str = "",
    ) -> dict[str, Any]:
        data = {
            "name": name,
            "description": description,
            "default_branch": "main",
            "archived": archived,
            "empty": empty,
            "template": template,
        }
        self.on("GET", f"/repos/apps/{name}", data)
        self.on(
            "GET",
            f"/repos/apps/{name}/branches/main",
            {"name": "main", "commit": {"id": sha}},
        )
        return data

    def file(self, repo: str, path: str, data: bytes, *, sha: str = "f" * 40) -> None:
        """A file on main: its contents metadata and its raw bytes."""
        self.on(
            "GET",
            f"/repos/apps/{repo}/contents/{path}",
            {
                "type": "file",
                "size": len(data),
                "sha": sha,
                "encoding": "base64",
                "content": base64.b64encode(data).decode(),
            },
        )
        self.on("GET", f"/repos/apps/{repo}/raw/{path}", content=data)


def tarball(top: str, files: dict[str, bytes]) -> bytes:
    """A tar.gz like Forgejo's archives: every entry under `<top>/`."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for path, data in files.items():
            info = tarfile.TarInfo(f"{top}/{path}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()
