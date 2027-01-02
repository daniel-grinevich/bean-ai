"""Attached files in what the model reads.

What a file costs in tokens is decided here, once, when it's attached:
- Images and short PDFs are sent as files.
- Text goes into the prompt until the message's files reach INLINE_CHARS.
- Anything longer is only named, with its first few lines. The agent opens the parts it needs with
  read_attachment and search_attachment (agents/tools/files.py).

The saved history keeps a marker instead of an image or PDF: the bytes stay in S3 and are fetched
again on the next turn.
"""

import asyncio
import re
from collections.abc import Callable, Sequence
from dataclasses import replace
from uuid import UUID

from pydantic_ai.messages import (
    BinaryContent,
    ModelMessage,
    ModelRequest,
    UserContent,
    UserPromptPart,
)

from ...core.database import Sessions
from ...lib.storage import StorageClient, StorageError
from ...models.artifact import Artifact
from ..artifacts import files as artifact_service
from ..artifacts.constants import (
    INLINE_CHARS,
    MAX_WHOLE_PDF_PAGES,
    PDF,
    PREVIEW_CHARS,
)
from ..artifacts.text import count_lines, count_pages, to_text

MARKER = re.compile(r"\[\[file ([0-9a-f-]{36})\]\]")


def unreadable(files: list[Artifact], provider: str) -> list[Artifact]:
    """The files this provider's models can't open. Our local models can't see pictures."""
    return [
        f for f in files if provider == "vllm" and f.content_type.startswith("image/")
    ]


async def with_files(
    message: str,
    files: list[Artifact],
    storage: StorageClient | None,
    provider: str,
) -> str | list[UserContent]:
    """The user's message with its files. Raises StorageError."""
    if not files:
        return message
    prompt: list[UserContent] = [message]
    room = INLINE_CHARS
    for file in files:
        data = await _download(storage, file)
        if await _send_whole(file, data, provider):
            prompt.append(f"Attached file: {file.filename}")
            prompt.append(_binary(file, data))
            continue
        text = await to_text(file.content_type, data)
        if text is None:
            prompt.append(
                f"Attached file: {file.filename} (a scan without text, so it can't be read)"
            )
        elif len(text) <= room:
            room -= len(text)
            prompt.append(f'<file name="{file.filename}">\n{text}\n</file>')
        else:
            lines = await asyncio.to_thread(count_lines, text)
            prompt.append(
                f'<file name="{file.filename}" id="{file.id}" lines="{lines}">\n'
                f"Too long to show here. Open it with read_attachment or search_attachment. It starts:\n"
                f"{text[:PREVIEW_CHARS]}\n</file>"
            )
    return prompt


async def _send_whole(file: Artifact, data: bytes, provider: str) -> bool:
    if file.content_type.startswith("image/"):
        return True
    return (
        file.content_type == PDF
        and provider != "vllm"
        and await count_pages(data) <= MAX_WHOLE_PDF_PAGES
    )


def without_bytes(history: list[ModelMessage]) -> list[ModelMessage]:
    """The history to save, with a marker instead of each stored file."""

    def swap(item: UserContent) -> UserContent:
        if isinstance(item, BinaryContent):
            marker = f"[[file {item.identifier}]]"
            # Only our files have an artifact id as their identifier (_binary).
            if _marker_id(marker):
                return marker
        return item

    return _map_prompts(history, swap)


async def with_bytes(
    sessions: Sessions,
    storage: StorageClient | None,
    conversation_id: UUID,
    history: list[ModelMessage],
    provider: str,
) -> list[ModelMessage]:
    """The saved history with its files back in. Raises StorageError.

    Only files attached in this conversation count, so typing a marker can't open anything else.
    """
    marked: set[UUID] = set()

    def find(item: UserContent) -> UserContent:
        if id := _marker_id(item):
            marked.add(id)
        return item

    _map_prompts(history, find)
    if not marked:
        return history
    async with sessions.begin() as session:
        stored = await artifact_service.in_conversation(session, conversation_id)

    contents: dict[UUID, UserContent] = {}
    for id in marked & stored.keys():
        file = stored[id]
        if provider != "vllm":
            contents[id] = _binary(file, await _download(storage, file))
        elif file.content_type == PDF:
            contents[id] = f"(Open it with read_attachment; its id is {id}.)"
        else:
            contents[id] = "(Not shown: the current model can't see pictures.)"

    def restore(item: UserContent) -> UserContent:
        id = _marker_id(item)
        return contents.get(id, item) if id else item

    return _map_prompts(history, restore)


def _binary(file: Artifact, data: bytes) -> BinaryContent:
    return BinaryContent(
        data=data, media_type=file.content_type, identifier=str(file.id)
    )


async def _download(storage: StorageClient | None, file: Artifact) -> bytes:
    if storage is None:
        raise StorageError("File storage isn't set up.")
    return await storage.download(file.storage_key)


def _marker_id(item: UserContent) -> UUID | None:
    match = MARKER.fullmatch(item) if isinstance(item, str) else None
    try:
        return UUID(match[1]) if match else None
    except ValueError:
        return None


def _map_prompts(
    history: Sequence[ModelMessage], change: Callable[[UserContent], UserContent]
) -> list[ModelMessage]:
    """A copy of the history with `change` applied to every item of the user's prompts."""
    return [
        replace(
            message,
            parts=[
                replace(part, content=[change(item) for item in part.content])
                if isinstance(part, UserPromptPart)
                and not isinstance(part.content, str)
                else part
                for part in message.parts
            ],
        )
        if isinstance(message, ModelRequest)
        else message
        for message in history
    ]
