"""Senior Dev Daniel's tools for the app platform: read `apps/*` repos, request apps, open PRs.

Forgejo does the work as bean-bot; before anything touches a repo, bean-perms asks Forgejo live
whether the logged-in user could do it themselves (lib/forgejo/permissions.py). Nothing is cached
between calls.

Failure handling, per path:
- Input the model can fix (a bad path, name or branch, a file that changed): ModelRetry, saying
  what to pass instead.
- Everything else fails closed and comes back as a tool result starting with `REFUSED:`, which the
  instructions tell the model to relay and not retry: no matching Forgejo account,
  permission too low, Forgejo unreachable or refusing, the database failing before a write.
  Every refusal is logged at WARNING.
- Missing Forgejo settings stop the whole run before any model request (AppPlatform.before_run).
"""

import functools
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field
from pydantic_ai import FunctionToolset, ModelRetry, RunContext
from pydantic_ai.capabilities import AbstractCapability

from ...lib.code_repos import RepoError, repo_path
from ...lib.code_repos.forgejo import ForgejoRepoSource
from ...lib.forgejo import ForgejoSettings
from ...lib.forgejo.client import (
    FileChange,
    ForgejoClient,
    ForgejoError,
    ForgejoUnreachable,
)
from ...lib.forgejo.permissions import (
    AccessDenied,
    UnknownForgejoUser,
    UserAccess,
    find_username,
)
from ...models.app_request import AppRequest
from ...models.pull_request import AgentPullRequest
from ...services import users as user_service
from ...services.apps import pull_requests as pull_request_service
from ...services.apps import requests as app_service
from ...services.apps.catalog import (
    APPS_ORG,
    CATALOG_REPO,
    MAX_DESCRIPTION,
    NAME_RE,
    TEMPLATES,
    app_name_problem,
    app_url,
    entry_json,
    entry_path,
)
from ..deps import AgentDeps
from ..errors import AgentUnavailable
from .constants import REFETCHABLE
from .engineering import MAX_BYTES, file_text

logger = logging.getLogger(__name__)

READ = {"repo.code": "read"}
WRITE = {"repo.code": "write", "repo.pulls": "write"}

MAX_LISTED = 2000
MAX_HITS = 200
MAX_CHANGE_FILES = 50
MAX_CHANGE_BYTES = 1_000_000
MAX_TITLE = 255
BRANCH_PREFIX = "bean/"
BRANCH_PART = re.compile(r"[a-z0-9][a-z0-9._-]*")
# Workflows never run on app repos (no Actions unit, no runner), but bean doesn't write them either.
BLOCKED_PATHS = (".forgejo", ".github/workflows")

app_tools: FunctionToolset[AgentDeps] = FunctionToolset()


class Refused(Exception):
    """The tool won't do it. The message is for the person, relayed by the model."""


def refusing[**P](tool: Callable[P, Awaitable[str]]) -> Callable[P, Awaitable[str]]:
    """Turn the fail-closed exceptions into a `REFUSED: <reason>` result, logged at WARNING."""

    @functools.wraps(tool)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> str:
        try:
            return await tool(*args, **kwargs)
        except (Refused, AccessDenied, UnknownForgejoUser) as e:
            reason = str(e)
        except ForgejoUnreachable as e:
            reason = f"Forgejo didn't answer ({e}). Try again later."
        except ForgejoError as e:
            if e.status == 401:
                reason = (
                    f"Forgejo rejected bean's token ({e}). An admin has to check FORGEJO_TOKEN "
                    f"and FORGEJO_PERMS_TOKEN."
                )
            else:
                reason = f"Forgejo refused the request ({e})."
        ctx = args[0]
        assert isinstance(ctx, RunContext)
        logger.warning("refused %s for %s: %s", tool.__name__, _who(ctx), reason)
        return f"REFUSED: {reason}"

    return wrapper


def _who(ctx: RunContext[AgentDeps]) -> str:
    user = ctx.deps.user
    return f"user {user.id} ({user.forgejo_username or 'no Forgejo user'})"


def _bot(ctx: RunContext[AgentDeps]) -> ForgejoClient:
    # AppPlatform.before_run refuses runs without it.
    assert ctx.deps.forgejo is not None
    return ctx.deps.forgejo.bot


def _perms(ctx: RunContext[AgentDeps]) -> ForgejoClient:
    # AppPlatform.before_run refuses runs without it.
    assert ctx.deps.forgejo is not None
    return ctx.deps.forgejo.perms


async def _db[T](
    ctx: RunContext[AgentDeps],
    fn: Callable[..., Awaitable[T]],
    *args: Any,
    **kwargs: Any,
) -> T:
    """Run one services function in its own unit of work (committed when it returns)."""
    async with ctx.deps.sessions.begin() as session:
        return await fn(session, *args, **kwargs)


async def _username(ctx: RunContext[AgentDeps]) -> str:
    """The logged-in user's Forgejo username, looked up by email (and saved) the first time."""
    user = ctx.deps.user
    if user.forgejo_username:
        return user.forgejo_username
    name = await find_username(_perms(ctx), APPS_ORG, user.email)
    try:
        await _db(ctx, user_service.set_forgejo_username, user.id, name)
    except user_service.ForgejoUsernameTaken:
        logger.warning(
            "Forgejo user %s matches user %s but another bean user has it",
            name,
            user.id,
        )
        raise Refused(
            f"The Forgejo user with your email ({name}) is already linked to another bean "
            f"user, so bean won't act as {name} for you. A maintainer has to sort out which "
            f"account is whose."
        ) from None
    except Exception:
        logger.exception("saving Forgejo username %s for user %s failed", name, user.id)
        raise Refused(
            f"Found your Forgejo user ({name}) but couldn't save it in bean's database. "
            f"Nothing was done; try again."
        ) from None
    return name


async def _access(
    ctx: RunContext[AgentDeps], username: str | None = None
) -> UserAccess:
    """The user's teams in `apps`, read now. Pass `username` if the caller already has it."""
    return await UserAccess.load(
        _perms(ctx), APPS_ORG, username or await _username(ctx)
    )


def _repo_name(repo: str) -> str:
    repo = repo.strip()
    if repo.startswith(f"{APPS_ORG}/"):
        repo = repo.removeprefix(f"{APPS_ORG}/")
    if not NAME_RE.fullmatch(repo):
        raise ModelRetry(
            f"{repo!r} isn't a repo name in the {APPS_ORG} org. Pass just the name, e.g. "
            f"coffee-timer; list_apps lists them."
        )
    return repo


async def _source(
    ctx: RunContext[AgentDeps], repo: str, ref: str
) -> tuple[ForgejoRepoSource, str]:
    """Check read access, then pin `ref` to a commit. Returns the source and a label for output."""
    repo = _repo_name(repo)
    await (await _access(ctx)).require(repo, READ)
    bot = _bot(ctx)
    info = await bot.get_repo(APPS_ORG, repo)
    if info is None:
        raise ModelRetry(
            f"There's no repo {APPS_ORG}/{repo}. list_apps lists the repos."
        )
    if info.empty:
        raise Refused(f"{APPS_ORG}/{repo} is empty: it has no commits to read yet.")
    sha = await bot.resolve_ref(APPS_ORG, repo, ref)
    if sha is None:
        raise ModelRetry(
            f"{APPS_ORG}/{repo} has no branch {ref!r}. Its default branch is "
            f"{info.default_branch!r}."
        )
    return ForgejoRepoSource(
        bot, APPS_ORG, repo, sha
    ), f"{APPS_ORG}/{repo} at {ref} ({sha[:12]})"


def _clean_path(path: str) -> str:
    try:
        clean = str(repo_path(path))
    except RepoError as e:
        raise ModelRetry(str(e)) from None
    return "" if clean == "." else clean


# --- reading --------------------------------------------------------------------------------


@app_tools.tool
@refusing
async def list_apps(ctx: RunContext[AgentDeps]) -> str:
    """List the repos in Forgejo's `apps` org that you can read.

    Each line has the repo name, its description, and whether it is a template, empty (created and
    waiting for its first commit) or archived. The other tools take one of these names as `repo`.
    """
    access = await _access(ctx)
    lines = []
    for repo in await _bot(ctx).list_org_repos(APPS_ORG):
        if not await access.allows(repo.name, READ):
            continue
        flags = [
            flag
            for flag, on in (
                ("template", repo.template),
                ("empty", repo.empty),
                ("archived", repo.archived),
            )
            if on
        ]
        tag = f" [{', '.join(flags)}]" if flags else ""
        lines.append(f"- {repo.name}{tag}: {repo.description or '(no description)'}")
    if not lines:
        return f"You can't read any repo in the {APPS_ORG} org."
    return "\n".join(lines)


@app_tools.tool
@refusing
async def list_files(
    ctx: RunContext[AgentDeps], repo: str, path: str = "", ref: str = "main"
) -> str:
    """List the files in an app repo, with their sizes in bytes, so you don't guess paths.

    Args:
        repo: Repo name in the `apps` org, e.g. `coffee-timer`.
        path: Only list files under this directory, e.g. `app` or `src/routes`. Empty for all.
        ref: Branch to read, e.g. `main` or a `bean/...` branch you opened.
    """
    source, label = await _source(ctx, repo, ref)
    under = _clean_path(path)
    prefix = f"{under}/" if under else ""
    entries, total = await source.list_files(MAX_LISTED)
    files = [e for e in entries if e.type != "tree" and e.path.startswith(prefix)]
    where = f" under {under}/" if under else ""
    lines = [f"{label}: {len(files)} files{where}"]
    lines += [
        f"{e.path}  (submodule)"
        if e.type == "commit"
        else f"{e.path}  ({e.size} bytes)"
        for e in files
    ]
    if total > len(entries):
        lines.append(
            f"[listing cut off: the repo has {total} entries, only the first {MAX_LISTED} were read]"
        )
    return "\n".join(lines)


@app_tools.tool
@refusing
async def search_files(
    ctx: RunContext[AgentDeps], repo: str, query: str, path: str = "", ref: str = "main"
) -> str:
    """Find lines containing some text in an app repo's files (case-insensitive, not a regex).

    Returns `path:line: text` for up to 200 matching lines. Skips binary files and files over 1 MB.

    Args:
        repo: Repo name in the `apps` org, e.g. `coffee-timer`.
        query: The text to look for, e.g. `healthz` or `CREATE TABLE`.
        path: Only search under this directory. Empty for the whole repo.
        ref: Branch to read, e.g. `main`.
    """
    if not query.strip():
        raise ModelRetry("Pass some text to search for.")
    source, label = await _source(ctx, repo, ref)
    try:
        hits, more = await source.search(query, _clean_path(path), MAX_HITS)
    except RepoError as e:
        raise ModelRetry(str(e)) from None
    if not hits:
        return f"No lines containing {query!r} in {label}."
    lines = [f"{label}: lines containing {query!r}"]
    lines += [f"{h.path}:{h.line}: {h.text}" for h in hits]
    if more:
        lines.append(f"[more than {MAX_HITS} matches; narrow the query or the path]")
    return "\n".join(lines)


@app_tools.tool(metadata=REFETCHABLE)
@refusing
async def read_file(
    ctx: RunContext[AgentDeps],
    repo: str,
    path: str,
    ref: str = "main",
    start_line: int = 1,
) -> str:
    """Read a UTF-8 text file from an app repo.

    A long file comes in parts, with a note at the end saying where to go on: read all of them before
    you change the file. Nothing after the first 100 KB can be read.

    Args:
        repo: Repo name in the `apps` org, e.g. `coffee-timer`.
        path: File path relative to the repo root, e.g. `deploy/app.yaml` or `AGENTS.md`.
        ref: Branch to read, e.g. `main` or a `bean/...` branch you opened.
        start_line: The first line to read, to go on in a long file.
    """
    source, _ = await _source(ctx, repo, ref)
    try:
        file = await source.read_file(path, MAX_BYTES)
    except RepoError as e:
        raise ModelRetry(str(e)) from None
    return file_text(file, path, start_line, ctx.deps.thread.budget.result_chars)


# --- writing --------------------------------------------------------------------------------


async def _mark_failed(
    ctx: RunContext[AgentDeps],
    fn: Callable[..., Awaitable[object]],
    row_id: UUID,
    error: str,
) -> None:
    try:
        await _db(ctx, fn, row_id, error=error)
    except Exception:
        logger.exception(
            "recording failure of %s %s failed (error: %s)",
            fn.__module__,
            row_id,
            error,
        )


async def _mark_open(
    ctx: RunContext[AgentDeps],
    fn: Callable[..., Awaitable[object]],
    row_id: UUID,
    pr_number: int,
    pr_url: str,
) -> str:
    """Record the opened PR. Returns a note for the result if that failed (the PR exists either way)."""
    try:
        await _db(ctx, fn, row_id, pr_number=pr_number, pr_url=pr_url)
    except Exception:
        logger.exception(
            "recording opened PR %s (%s %s) failed", pr_url, fn.__module__, row_id
        )
        return (
            " (bean couldn't record it in its database; that's logged, the PR is fine)"
        )
    return ""


async def _record_opening(
    ctx: RunContext[AgentDeps],
    fn: Callable[..., Awaitable[AppRequest | AgentPullRequest]],
    **fields: Any,
) -> UUID:
    """Insert the 'opening' row and return its id. Nothing is opened in Forgejo without it."""
    try:
        return (await _db(ctx, fn, **fields)).id
    except app_service.AppNameTaken:
        raise ModelRetry(
            f"Someone already asked bean for an app called {fields.get('name')} and that request "
            f"is still open or merged. Pick another name, or check list_apps."
        ) from None
    except Exception:
        logger.exception("recording %s before opening it failed", fn.__module__)
        raise Refused(
            "bean couldn't record this in its database, so it opened nothing. Try again later."
        ) from None


async def _delete_branch(bot: ForgejoClient, repo: str, branch: str) -> str:
    try:
        await bot.delete_branch(APPS_ORG, repo, branch)
    except (ForgejoError, ForgejoUnreachable) as e:
        logger.error(
            "deleting branch %s on %s/%s after a failed PR failed: %s",
            branch,
            APPS_ORG,
            repo,
            e,
        )
        return f"Deleting the branch failed too ({e}); a maintainer can delete {branch} by hand."
    return f"The branch {branch} was deleted again."


async def _commit_and_open_pr(
    ctx: RunContext[AgentDeps],
    *,
    repo: str,
    base: str,
    branch: str,
    files: list[FileChange],
    message: str,
    title: str,
    body: str,
    mark_failed: Callable[..., Awaitable[object]],
    row_id: UUID,
) -> tuple[str, int, str]:
    """One commit on a new branch, then a PR to `base`. Returns (commit sha, PR number, PR URL).

    On failure the row is marked failed; a branch whose PR couldn't be opened is deleted again.
    """
    bot = _bot(ctx)
    try:
        sha = await bot.change_files(
            APPS_ORG, repo, base=base, new_branch=branch, message=message, files=files
        )
    except ForgejoError as e:
        await _mark_failed(ctx, mark_failed, row_id, str(e))
        if e.status == 422:
            raise ModelRetry(
                f"Forgejo refused the commit: {e.message}. If branch {branch} exists already, "
                f"pick a new {BRANCH_PREFIX} branch name."
            ) from None
        if e.status == 409:
            raise ModelRetry(
                f"A file changed on {base} since it was read ({e.message}). Read it again and "
                f"call again."
            ) from None
        raise
    except ForgejoUnreachable as e:
        await _mark_failed(ctx, mark_failed, row_id, str(e))
        raise Refused(
            f"Forgejo didn't answer while committing ({e}). Branch {branch} on {APPS_ORG}/{repo} "
            f"may or may not exist now; check it in Forgejo before trying again."
        ) from None

    try:
        pr = await bot.create_pull(
            APPS_ORG, repo, base=base, head=branch, title=title, body=body
        )
    except (ForgejoError, ForgejoUnreachable) as e:
        cleanup = await _delete_branch(bot, repo, branch)
        await _mark_failed(ctx, mark_failed, row_id, f"{e}; {cleanup}")
        raise Refused(
            f"The commit was pushed to {branch} on {APPS_ORG}/{repo}, but opening the PR failed "
            f"({e}). {cleanup}"
        ) from None
    return sha, pr.number, pr.url


@app_tools.tool
@refusing
async def request_app(
    ctx: RunContext[AgentDeps],
    name: str,
    template: Literal["template-static", "template-dynamic", "template-tanstack"],
    description: str,
) -> str:
    """Ask the app platform for a new app repo: opens a PR on `apps/catalog` adding `apps/<name>.json`.

    Nothing is created until a maintainer merges that PR. Then the platform creates the repo
    `apps/<name>` from the template, builds it and serves it at https://<name>.tailf9a785.ts.net.

    Args:
        name: The app's name: lowercase letters, digits and `-`, starting with a letter, at most 30
            characters, e.g. `coffee-timer`. It becomes the repo name and the hostname.
        template: `template-static` (a static site, no database), `template-dynamic` (FastAPI and
            Postgres) or `template-tanstack` (TanStack Start in TypeScript, on Bun, with Postgres).
        description: One line saying what the app is for, at most 255 characters.
    """
    problem = app_name_problem(name)
    if problem:
        raise ModelRetry(problem)
    if template not in TEMPLATES:
        raise ModelRetry(f"template must be one of: {', '.join(TEMPLATES)}.")
    description = " ".join(description.split())
    if not description or len(description) > MAX_DESCRIPTION:
        raise ModelRetry(f"description must be 1 to {MAX_DESCRIPTION} characters.")

    username = await _username(ctx)
    await (await _access(ctx, username)).require(CATALOG_REPO, WRITE)
    bot = _bot(ctx)
    if await bot.get_repo(APPS_ORG, name) is not None:
        raise ModelRetry(
            f"{APPS_ORG}/{name} exists already. Pick another name, or change that app with "
            f"propose_change."
        )
    template_repo = await bot.get_repo(APPS_ORG, template)
    if template_repo is None or not template_repo.template:
        raise Refused(
            f"{APPS_ORG}/{template} isn't a template repo right now, so the platform would refuse "
            f"the request. A maintainer has to check the templates."
        )
    catalog = await bot.get_repo(APPS_ORG, CATALOG_REPO)
    if catalog is None:
        raise Refused(
            f"{APPS_ORG}/{CATALOG_REPO} doesn't exist. A maintainer has to set it up."
        )
    if await bot.get_contents(
        APPS_ORG, CATALOG_REPO, entry_path(name), catalog.default_branch
    ):
        raise ModelRetry(
            f"{name} is in the catalog already (merged), so the platform creates or created it. "
            f"Check list_apps; pick another name for a different app."
        )

    row_id = await _record_opening(
        ctx,
        app_service.record_opening,
        user_id=ctx.deps.user.id,
        name=name,
        template=template,
        description=description,
    )
    # The request's id in the name: a branch left over from an earlier, closed request for the
    # same name can't block this one (the model can't pick this branch name).
    branch = f"{BRANCH_PREFIX}request-{name}-{row_id.hex[:8]}"
    _, number, url = await _commit_and_open_pr(
        ctx,
        repo=CATALOG_REPO,
        base=catalog.default_branch,
        branch=branch,
        files=[
            FileChange(
                "create",
                entry_path(name),
                content=entry_json(
                    name, template, description, f"{username} (via bean)"
                ),
            )
        ],
        message=f"catalog: request {name} from {template}",
        title=f"Request app {name} ({template})",
        body=(
            f"{description}\n\n"
            f"- repo: `{APPS_ORG}/{name}` from `{template}` ({TEMPLATES[template]})\n"
            f"- URL once deployed: {app_url(name)}\n\n"
            f"Opened by bean (Senior Dev Daniel) for Forgejo user {username}. Merging asks the "
            f"reconciler to create the repo."
        ),
        mark_failed=app_service.mark_failed,
        row_id=row_id,
    )
    note = await _mark_open(ctx, app_service.mark_open, row_id, number, url)
    logger.info("opened catalog PR %s for %s (%s)", url, name, _who(ctx))
    return (
        f"Opened PR #{number} on {APPS_ORG}/{CATALOG_REPO}: {url}{note}. It asks for "
        f"{APPS_ORG}/{name} from {template}. Nothing exists yet: a maintainer has to merge it. "
        f"Within about 5 minutes of the merge the platform creates the repo (it can still refuse "
        f"the name, e.g. if {name} is already taken on the tailnet), builds it and serves it at "
        f"{app_url(name)}. None of that has been checked."
    )


class FileEdit(BaseModel):
    path: str = Field(
        description="File path relative to the repo root, e.g. `app/main.py`."
    )
    content: str | None = Field(
        default=None,
        description="The file's whole new content (UTF-8 text). Null to delete the file.",
    )


def _branch_problem(branch: str) -> str | None:
    rest = branch.removeprefix(BRANCH_PREFIX)
    parts = rest.split("/")
    if (
        not branch.startswith(BRANCH_PREFIX)
        or len(branch) > 100
        or not all(BRANCH_PART.fullmatch(p) for p in parts)
        or ".." in branch
        or branch.endswith((".lock", "."))
    ):
        return (
            f"{branch!r} isn't allowed: bean only creates new branches named {BRANCH_PREFIX}<topic>, "
            f"lowercase letters, digits, '.', '_' and '-', e.g. {BRANCH_PREFIX}add-notes-page."
        )
    return None


def _blocked(path: str) -> bool:
    folded = path.casefold()
    return any(folded == b or folded.startswith(b + "/") for b in BLOCKED_PATHS)


@app_tools.tool
@refusing
async def propose_change(
    ctx: RunContext[AgentDeps],
    repo: str,
    branch: str,
    title: str,
    description: str,
    files: list[FileEdit],
) -> str:
    """Commit changes to several files on a new branch, in one commit, and open a PR to `main`.

    It never commits to `main`: a maintainer reviews and merges the PR, and only then does the
    platform build and deploy it. Read each file you change first; `content` replaces the whole
    file.

    Args:
        repo: Repo name in the `apps` org, e.g. `coffee-timer`.
        branch: A new branch, `bean/<topic>`, e.g. `bean/add-notes-page`. It must not exist yet.
        title: The PR title, e.g. `Add a notes page`.
        description: The PR description: what changed and why, and how to check it.
        files: Every file to create, change or delete, at most 50 and 1 MB in all.
    """
    repo = _repo_name(repo)
    if repo == CATALOG_REPO:
        raise Refused(
            "bean doesn't change apps/catalog directly; request_app asks for new apps."
        )
    if repo.startswith("template-"):
        raise Refused(
            f"bean doesn't change the templates ({APPS_ORG}/{repo}); a maintainer does."
        )
    problem = _branch_problem(branch)
    if problem:
        raise ModelRetry(problem)
    title = " ".join(title.split())
    if not title or len(title) > MAX_TITLE:
        raise ModelRetry(f"title must be 1 to {MAX_TITLE} characters.")
    if not files or len(files) > MAX_CHANGE_FILES:
        raise ModelRetry(f"Pass 1 to {MAX_CHANGE_FILES} files.")
    paths = [_clean_path(f.path) for f in files]
    if "" in paths:
        raise ModelRetry("Every file needs a path, relative to the repo root.")
    if len(set(paths)) != len(paths):
        raise ModelRetry("Each path may appear only once.")
    blocked = [p for p in paths if _blocked(p)]
    if blocked:
        raise Refused(
            f"bean doesn't write CI workflows or Forgejo config ({', '.join(blocked)}): they never "
            f"run on app repos. Leave those files out."
        )
    contents = [None if f.content is None else f.content.encode() for f in files]
    if sum(len(c) for c in contents if c) > MAX_CHANGE_BYTES:
        raise ModelRetry(
            f"The change is over {MAX_CHANGE_BYTES // 1_000_000} MB; split it up."
        )

    username = await _username(ctx)
    await (await _access(ctx, username)).require(repo, WRITE)
    bot = _bot(ctx)
    info = await bot.get_repo(APPS_ORG, repo)
    if info is None:
        raise ModelRetry(
            f"There's no repo {APPS_ORG}/{repo}. list_apps lists the repos."
        )
    if info.template:
        raise Refused(
            f"{APPS_ORG}/{repo} is a template; bean doesn't change templates."
        )
    if info.archived:
        raise Refused(f"{APPS_ORG}/{repo} is archived; it can't be changed.")
    if info.empty:
        raise Refused(
            f"{APPS_ORG}/{repo} is empty, so there is no {info.default_branch} to branch from."
        )
    base = info.default_branch
    if (
        branch == base
    ):  # can't happen with the bean/ prefix; refused in code all the same
        raise Refused(f"bean never commits to {base}.")
    base_sha = await bot.resolve_ref(APPS_ORG, repo, base)
    if base_sha is None:
        raise Refused(f"{APPS_ORG}/{repo} has no {base} branch to open a PR against.")

    changes: list[FileChange] = []
    for path, content in zip(paths, contents, strict=True):
        existing = await bot.get_contents(APPS_ORG, repo, path, base_sha)
        if existing is not None and existing.type != "file":
            raise ModelRetry(f"{path!r} is a {existing.type} on {base}, not a file.")
        if content is None:
            if existing is None:
                raise ModelRetry(
                    f"{path!r} doesn't exist on {base}, so it can't be deleted."
                )
            changes.append(FileChange("delete", path, sha=existing.sha))
        elif existing is None:
            changes.append(FileChange("create", path, content=content))
        else:
            changes.append(
                FileChange("update", path, content=content, sha=existing.sha)
            )

    row_id = await _record_opening(
        ctx,
        pull_request_service.record_opening,
        user_id=ctx.deps.user.id,
        repo_owner=APPS_ORG,
        repo_name=repo,
        head_branch=branch,
        base_branch=base,
    )
    sha, number, url = await _commit_and_open_pr(
        ctx,
        repo=repo,
        base=base,
        branch=branch,
        files=changes,
        message=f"{title}\n\n{description.strip()}\n\nRequested by {username} via bean.",
        title=title,
        body=(
            f"{description.strip()}\n\n---\nOpened by bean (Senior Dev Daniel) for Forgejo user "
            f"{username}. Merging deploys it to {app_url(repo)}."
        ),
        mark_failed=pull_request_service.mark_failed,
        row_id=row_id,
    )
    note = await _mark_open(ctx, pull_request_service.mark_open, row_id, number, url)
    logger.info("opened PR %s on %s/%s (%s)", url, APPS_ORG, repo, _who(ctx))
    return (
        f"Opened PR #{number} on {APPS_ORG}/{repo}: {url}{note}, branch {branch}, commit "
        f"{sha[:12]}, {len(changes)} files. It isn't merged or deployed: a maintainer has to "
        f"review and merge it. After the merge the platform builds main and deploys it to "
        f"{app_url(repo)}, usually within 10 minutes. None of that has been checked."
    )


@dataclass
class AppPlatform(AbstractCapability[AgentDeps]):
    """Read `apps/*` repos, request apps and open PRs on Forgejo. In agents.yaml: `capabilities: [AppPlatform]`."""

    def get_toolset(self) -> FunctionToolset[AgentDeps]:
        return app_tools

    async def before_run(self, ctx: RunContext[AgentDeps]) -> None:
        # Fail closed, before any model request: without Forgejo nothing here can work.
        if ctx.deps.forgejo is not None:
            return
        missing = ForgejoSettings().missing()
        if missing:
            raise AgentUnavailable(
                f"{', '.join(missing)} {'is' if len(missing) == 1 else 'are'} not set, so this "
                f"agent can't reach Forgejo."
            )
        raise AgentUnavailable(
            "This run has no Forgejo client, so this agent can't reach Forgejo."
        )
