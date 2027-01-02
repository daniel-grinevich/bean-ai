import codecs
from dataclasses import dataclass

from pydantic_ai import FunctionToolset, ModelRetry, RunContext
from pydantic_ai.capabilities import AbstractCapability

from ...lib.code_repos import RepoError, RepoFile
from ..deps import AgentDeps
from ..errors import AgentUnavailable
from .constants import REFETCHABLE

MAX_BYTES = 100_000

repo_files: FunctionToolset[AgentDeps] = FunctionToolset()


@repo_files.tool(metadata=REFETCHABLE)
async def read_repo_file(
    ctx: RunContext[AgentDeps], path: str, start_line: int = 1
) -> str:
    """Read a UTF-8 text file from the repository.

    A long file comes in parts, with a note at the end saying where to go on. Nothing after the
    first 100 KB can be read.

    Args:
        path: File path relative to the repository root, e.g. `backend/pyproject.toml`.
        start_line: The first line to read, to go on in a long file.
    """
    repo = ctx.deps.repo
    assert repo is not None  # RepoFiles.before_run refuses runs without one
    try:
        file = await repo.read_file(path, MAX_BYTES)
    except RepoError as e:
        raise ModelRetry(str(e)) from None
    return file_text(file, path, start_line, ctx.deps.thread.budget.result_chars)


def file_text(file: RepoFile, path: str, start_line: int, max_chars: int) -> str:
    """A file read with max_bytes=MAX_BYTES as text for the model: all of it, or the lines that fit.
    Raises ModelRetry if it isn't UTF-8."""
    truncated = file.size > MAX_BYTES
    try:
        # final=False drops a multi-byte character split by the cut instead of raising on it.
        text = codecs.getincrementaldecoder("utf-8")().decode(
            file.data, final=not truncated
        )
    except UnicodeDecodeError:
        raise ModelRetry(
            f"{path!r} is not UTF-8 text (probably binary). Read a text file instead."
        ) from None
    if start_line != 1 or len(text) > max_chars:
        text = _lines(text, path, start_line, max_chars)
    if truncated:
        text += f"\n\n[truncated: file is {file.size} bytes, only the first {MAX_BYTES} were read]"
    return text


def _lines(text: str, path: str, start: int, max_chars: int) -> str:
    """Without line numbers, because the model copies the text into its changes."""
    lines = text.splitlines(keepends=True)
    if not 1 <= start <= len(lines):
        return f"{path} has lines 1 to {len(lines)}."
    end, used = start - 1, 0
    while end < len(lines) and used + len(lines[end]) <= max_chars:
        used += len(lines[end])
        end += 1
    if end < start:
        note = f"[line {start} of {len(lines)}, cut: it is too long to show]"
        return f"{lines[start - 1][:max_chars]}\n\n{note}"
    more = f" Go on with start_line={end + 1}." if end < len(lines) else ""
    shown = "".join(lines[start - 1 : end])
    return f"{shown}\n\n[lines {start} to {end} of {len(lines)}.{more}]"


@dataclass
class RepoFiles(AbstractCapability[AgentDeps]):
    """Read-only access to the run's repository (`deps.repo`). In agents.yaml: `capabilities: [RepoFiles]`."""

    def get_toolset(self) -> FunctionToolset[AgentDeps]:
        return repo_files

    async def before_run(self, ctx: RunContext[AgentDeps]) -> None:
        # Fail closed, before any model request: no repository means this agent doesn't run.
        if ctx.deps.repo is None:
            raise AgentUnavailable(
                "No repository is selected, so this agent can't read code."
            )
