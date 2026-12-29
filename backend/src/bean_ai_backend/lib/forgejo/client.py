"""A thin async client for the Forgejo endpoints bean uses (Forgejo 15, /api/v1).

One method per endpoint, returning only the fields bean reads. Errors come back as two exceptions:
ForgejoError (Forgejo answered with a 4xx) and ForgejoUnreachable (no usable answer: connection
or TLS failure, timeout, or a 5xx). Callers decide what each status means for them.
"""

import base64
import re
from dataclasses import dataclass
from typing import Any, Literal, Self
from urllib.parse import quote

import httpx

from .config import ForgejoSettings

TIMEOUT_SECONDS = 15.0
# Forgejo's own cap on a page of tree entries is [api] DEFAULT_GIT_TREES_PER_PAGE (1000 by default).
TREE_PAGE = 1000
LIST_PAGE = 50

_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


class ForgejoError(Exception):
    """Forgejo answered a request with a 4xx status."""

    def __init__(self, method: str, path: str, status: int, message: str) -> None:
        super().__init__(f"{method} {path}: HTTP {status}: {message}")
        self.status = status
        self.message = message


class ForgejoUnreachable(Exception):
    """No usable answer from Forgejo: connection or TLS failure, timeout, or a 5xx."""


class TooLarge(Exception):
    """A download was bigger than the caller allowed."""


@dataclass(frozen=True)
class Repo:
    name: str
    description: str
    default_branch: str
    archived: bool
    empty: bool
    template: bool


@dataclass(frozen=True)
class TreeEntry:
    path: str
    type: str  # blob, tree or commit (a submodule)
    size: int


@dataclass(frozen=True)
class Contents:
    type: Literal["file", "dir", "symlink", "submodule"]
    size: int
    sha: str


@dataclass(frozen=True)
class PullRequest:
    number: int
    url: str


@dataclass(frozen=True)
class Team:
    id: int
    name: str
    permission: str  # none, read, write, admin or owner
    includes_all_repositories: bool
    units_map: dict[str, str]  # e.g. {"repo.code": "write", "repo.pulls": "read"}


@dataclass(frozen=True)
class Member:
    login: str
    email: str


@dataclass(frozen=True)
class FileChange:
    """One file in a multi-file commit (POST /repos/{o}/{r}/contents)."""

    operation: Literal["create", "update", "delete"]
    path: str
    content: bytes | None = None  # create and update
    sha: str | None = None  # update and delete: the blob sha on the base branch


def _seg(value: str) -> str:
    """One URL path segment, fully escaped."""
    return quote(value, safe="")


def _path(value: str) -> str:
    """A path inside a repo or a branch name: escaped, with its slashes kept."""
    return quote(value, safe="/")


class ForgejoClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=f"{base_url.rstrip('/')}/api/v1",
            headers={"Authorization": f"token {token}", "Accept": "application/json"},
            timeout=TIMEOUT_SECONDS,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    # --- plumbing ---------------------------------------------------------------------------

    @staticmethod
    def _check(method: str, path: str, response: httpx.Response) -> None:
        if response.status_code < 400:
            return
        try:
            body = response.json()
            message = (
                str(body.get("message") or body)
                if isinstance(body, dict)
                else str(body)
            )
        except ValueError:
            message = response.text
        message = message[:300]
        if response.status_code >= 500:
            raise ForgejoUnreachable(
                f"{method} {path}: HTTP {response.status_code}: {message}"
            )
        raise ForgejoError(method, path, response.status_code, message)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
    ) -> httpx.Response:
        try:
            response = await self._http.request(method, path, params=params, json=json)
        except httpx.HTTPError as e:
            raise ForgejoUnreachable(f"{method} {path}: {type(e).__name__}: {e}") from e
        self._check(method, path, response)
        return response

    async def _get_or_none(
        self, path: str, params: dict[str, Any] | None = None
    ) -> Any:
        """GET returning the JSON body, or None on 404."""
        try:
            return (await self._request("GET", path, params=params)).json()
        except ForgejoError as e:
            if e.status == 404:
                return None
            raise

    async def _download(
        self,
        path: str,
        max_bytes: int,
        *,
        params: dict[str, Any] | None = None,
        whole: bool,
    ) -> tuple[bytes, bool]:
        """Stream a body, keeping at most `max_bytes`. Returns (data, cut_off).

        With whole=True a bigger body raises TooLarge instead of being cut off.
        """
        chunks: list[bytes] = []
        kept = 0
        try:
            # Archives may be served by a redirect to storage; httpx drops the token on a cross-host hop.
            async with self._http.stream(
                "GET", path, params=params, follow_redirects=True
            ) as response:
                if response.status_code >= 400:
                    await response.aread()
                    self._check("GET", path, response)
                async for chunk in response.aiter_bytes():
                    room = max_bytes - kept
                    if len(chunk) > room:
                        if whole:
                            raise TooLarge(f"GET {path}: more than {max_bytes} bytes")
                        chunks.append(chunk[:room])
                        return b"".join(chunks), True
                    chunks.append(chunk)
                    kept += len(chunk)
        except httpx.HTTPError as e:
            raise ForgejoUnreachable(f"GET {path}: {type(e).__name__}: {e}") from e
        return b"".join(chunks), False

    async def _pages(
        self, path: str, params: dict[str, Any] | None = None
    ) -> list[Any]:
        """Every item of a paged list endpoint (limit/page), until a short page."""
        items: list[Any] = []
        page = 1
        while True:
            response = await self._request(
                "GET", path, params={**(params or {}), "limit": LIST_PAGE, "page": page}
            )
            batch = response.json()
            items.extend(batch)
            if len(batch) < LIST_PAGE:
                return items
            page += 1

    # --- repos ------------------------------------------------------------------------------

    @staticmethod
    def _repo(data: dict[str, Any]) -> Repo:
        return Repo(
            name=data["name"],
            description=data.get("description") or "",
            default_branch=data.get("default_branch") or "",
            archived=bool(data.get("archived")),
            empty=bool(data.get("empty")),
            template=bool(data.get("template")),
        )

    async def get_repo(self, owner: str, repo: str) -> Repo | None:
        """GET /repos/{owner}/{repo}; None if it doesn't exist (or bean-bot can't see it)."""
        data = await self._get_or_none(f"/repos/{_seg(owner)}/{_seg(repo)}")
        return None if data is None else self._repo(data)

    async def list_org_repos(self, org: str) -> list[Repo]:
        """GET /orgs/{org}/repos, every page."""
        return [self._repo(r) for r in await self._pages(f"/orgs/{_seg(org)}/repos")]

    async def resolve_ref(self, owner: str, repo: str, ref: str) -> str | None:
        """The commit sha of branch `ref` (a full sha is returned as is); None if there's no such branch."""
        if _SHA.fullmatch(ref):
            return ref
        data = await self._get_or_none(
            f"/repos/{_seg(owner)}/{_seg(repo)}/branches/{_path(ref)}"
        )
        return None if data is None else data["commit"]["id"]

    async def get_tree(
        self, owner: str, repo: str, sha: str, max_entries: int
    ) -> tuple[list[TreeEntry], int]:
        """The recursive tree at commit `sha`: (up to max_entries entries, total count).

        Forgejo sets `truncated` on every page once the total is over a page (services/repository/
        files/tree.go), so this pages by `total_count` instead.
        """
        entries: list[TreeEntry] = []
        page = 1
        while True:
            data = (
                await self._request(
                    "GET",
                    f"/repos/{_seg(owner)}/{_seg(repo)}/git/trees/{_seg(sha)}",
                    params={"recursive": "true", "per_page": TREE_PAGE, "page": page},
                )
            ).json()
            batch = data.get("tree") or []
            entries.extend(
                TreeEntry(path=e["path"], type=e["type"], size=int(e.get("size") or 0))
                for e in batch
            )
            total = int(data.get("total_count") or 0)
            if not batch or len(entries) >= min(total, max_entries):
                return entries[:max_entries], total
            page += 1

    async def get_contents(
        self, owner: str, repo: str, path: str, ref: str
    ) -> Contents | None:
        """GET /repos/{o}/{r}/contents/{path}?ref=; None if nothing is at that path."""
        data = await self._get_or_none(
            f"/repos/{_seg(owner)}/{_seg(repo)}/contents/{_path(path)}", {"ref": ref}
        )
        if data is None:
            return None
        if isinstance(data, list):  # a directory lists its entries
            return Contents(type="dir", size=0, sha="")
        return Contents(
            type=data["type"], size=int(data.get("size") or 0), sha=data["sha"]
        )

    async def read_raw(
        self, owner: str, repo: str, path: str, ref: str, max_bytes: int
    ) -> bytes:
        """GET /repos/{o}/{r}/raw/{path}?ref=, at most `max_bytes` of it."""
        data, _ = await self._download(
            f"/repos/{_seg(owner)}/{_seg(repo)}/raw/{_path(path)}",
            max_bytes,
            params={"ref": ref},
            whole=False,
        )
        return data

    async def get_archive(
        self, owner: str, repo: str, sha: str, max_bytes: int
    ) -> bytes:
        """GET /repos/{o}/{r}/archive/{sha}.tar.gz. Raises TooLarge over `max_bytes`."""
        data, _ = await self._download(
            f"/repos/{_seg(owner)}/{_seg(repo)}/archive/{_seg(sha)}.tar.gz",
            max_bytes,
            whole=True,
        )
        return data

    # --- writes (bean-bot) --------------------------------------------------------------------

    async def change_files(
        self,
        owner: str,
        repo: str,
        *,
        base: str,
        new_branch: str,
        message: str,
        files: list[FileChange],
    ) -> str:
        """One commit with every change, on a new branch made from `base`. Returns the commit sha.

        POST /repos/{o}/{r}/contents. A `new_branch` that exists already is a 422.
        """
        body = {
            "branch": base,
            "new_branch": new_branch,
            "message": message,
            "files": [
                {
                    "operation": f.operation,
                    "path": f.path,
                    **(
                        {"content": base64.b64encode(f.content).decode()}
                        if f.content is not None
                        else {}
                    ),
                    **({"sha": f.sha} if f.sha else {}),
                }
                for f in files
            ],
        }
        response = await self._request(
            "POST", f"/repos/{_seg(owner)}/{_seg(repo)}/contents", json=body
        )
        return response.json()["commit"]["sha"]

    async def create_pull(
        self, owner: str, repo: str, *, base: str, head: str, title: str, body: str
    ) -> PullRequest:
        """POST /repos/{o}/{r}/pulls."""
        data = (
            await self._request(
                "POST",
                f"/repos/{_seg(owner)}/{_seg(repo)}/pulls",
                json={"base": base, "head": head, "title": title, "body": body},
            )
        ).json()
        return PullRequest(number=int(data["number"]), url=data["html_url"])

    async def delete_branch(self, owner: str, repo: str, branch: str) -> None:
        """DELETE /repos/{o}/{r}/branches/{branch}."""
        await self._request(
            "DELETE", f"/repos/{_seg(owner)}/{_seg(repo)}/branches/{_path(branch)}"
        )

    # --- org structure (bean-perms) -----------------------------------------------------------

    async def list_org_teams(self, org: str) -> list[Team]:
        """GET /orgs/{org}/teams (needs org membership)."""
        return [
            Team(
                id=int(t["id"]),
                name=t["name"],
                permission=t.get("permission") or "none",
                includes_all_repositories=bool(t.get("includes_all_repositories")),
                units_map=dict(t.get("units_map") or {}),
            )
            for t in await self._pages(f"/orgs/{_seg(org)}/teams")
        ]

    async def is_team_member(self, team_id: int, username: str) -> bool:
        """GET /teams/{id}/members/{username}: 200 member, 404 not (the caller must own the org)."""
        return (
            await self._get_or_none(f"/teams/{team_id}/members/{_seg(username)}")
            is not None
        )

    async def team_has_repo(self, team_id: int, org: str, repo: str) -> bool:
        """GET /teams/{id}/repos/{org}/{repo}: 200 the team has the repo, 404 not."""
        return (
            await self._get_or_none(f"/teams/{team_id}/repos/{_seg(org)}/{_seg(repo)}")
            is not None
        )

    async def list_org_members(self, org: str) -> list[Member]:
        """GET /orgs/{org}/members. Emails a user keeps private come back as a placeholder."""
        return [
            Member(login=m["login"], email=m.get("email") or "")
            for m in await self._pages(f"/orgs/{_seg(org)}/members")
        ]


@dataclass(frozen=True)
class Forgejo:
    """bean's two Forgejo accounts, opened and closed together.

    They are separate so that neither token can do everything: `bot` can write but can't see who is
    in which team, and `perms` can see that but can't write.
    """

    # bean-bot (write:repository, write:issue, read:organization): reads repos, pushes bean/*
    # branches, opens PRs.
    bot: ForgejoClient
    # bean-perms (apps Owners, read:organization only): asks who is in which team.
    perms: ForgejoClient

    @classmethod
    def from_env(cls) -> Self | None:
        """None unless every Forgejo setting is set."""
        env = ForgejoSettings()
        if env.missing():
            return None
        return cls(
            bot=ForgejoClient(env.url, env.token),
            perms=ForgejoClient(env.url, env.perms_token),
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        try:
            await self.bot.aclose()
        finally:
            await self.perms.aclose()
