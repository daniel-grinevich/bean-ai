"""Reading files the user attached, a piece at a time.

Long files aren't in the prompt (services/chat/files.py), so this is how an agent sees them. Every
answer is capped at READ_CHARS, about 2,000 tokens.
"""

import asyncio
from dataclasses import dataclass
from uuid import UUID

from pydantic_ai import FunctionToolset, ModelRetry, RunContext
from pydantic_ai.capabilities import AbstractCapability

from ...lib.storage import StorageError
from ...services.artifacts import files as service
from ...services.artifacts.text import read_lines, search_lines, to_text
from ..deps import AgentDeps
from .constants import REFETCHABLE

file_tools: FunctionToolset[AgentDeps] = FunctionToolset()


@file_tools.tool(metadata=REFETCHABLE)
async def read_attachment(
    ctx: RunContext[AgentDeps], file_id: UUID, start_line: int = 1
) -> str:
    """Read part of an attached file that was too long to show. Returns numbered lines and says
    where to go on. To find something in a long file, use `search_attachment` first.

    Args:
        file_id: The id next to the file's name.
        start_line: The first line to read.
    """
    text = await _text(ctx.deps, file_id)
    return await asyncio.to_thread(read_lines, text, start_line)


@file_tools.tool(metadata=REFETCHABLE)
async def search_attachment(
    ctx: RunContext[AgentDeps], file_id: UUID, query: str
) -> str:
    """Find the lines of an attached file that contain a word or phrase, with their line numbers.
    It matches the exact text, ignoring case, so try other words if nothing comes back.

    Args:
        file_id: The id next to the file's name.
        query: The word or phrase to look for.
    """
    text = await _text(ctx.deps, file_id)
    return await asyncio.to_thread(search_lines, text, query)


async def _text(deps: AgentDeps, file_id: UUID) -> str:
    # The model picks the id, so check that the file is this user's. A StorageError ends the turn.
    if deps.storage is None:
        raise StorageError("File storage isn't set up.")
    try:
        async with deps.sessions.begin() as session:
            [file] = await service.require(session, deps.user.id, [file_id])
    except service.ArtifactNotFound:
        raise ModelRetry(
            f"There is no file {file_id}. Use an id from an attached file."
        ) from None
    text = await to_text(
        file.content_type, await deps.storage.download(file.storage_key)
    )
    if text is None:
        raise ModelRetry(f"{file.filename} has no text to read.")
    return text


@dataclass
class Files(AbstractCapability[AgentDeps]):
    """Reads attached files a piece at a time. Every agent has it."""

    def get_toolset(self) -> FunctionToolset[AgentDeps]:
        return file_tools
