"""Files users upload: the bytes go to S3, and three tables say what and whose they are.

Always scoped to one user. Someone else's file behaves exactly like one that doesn't exist.
"""

import logging
from io import BytesIO
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.database import Sessions
from ...lib.storage import StorageClient, StorageError
from ...models.artifact import Artifact, MessageArtifact, UserArtifact
from ...models.message import Message
from .constants import (
    MAX_FILE_BYTES,
    MAX_FILENAME_LENGTH,
    MAX_IMAGE_BYTES,
    PDF,
    SIGNATURES,
    TEXT,
)
from .text import UnreadablePdf, count_pages

logger = logging.getLogger(__name__)


class FileNotAllowed(ValueError):
    """Bean can't take this file. The message says why, for the user."""


class FileTooBig(FileNotAllowed):
    pass


class ArtifactNotFound(LookupError):
    pass


def clean_filename(name: str | None) -> str:
    """The name on one line, without a path: it's shown to people and put in prompts."""
    name = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(c for c in name if c.isprintable() and c not in '<>"').strip()
    return name[-MAX_FILENAME_LENGTH:] or "file"


async def check_file(data: bytes) -> str:
    """The content type, worked out from the bytes. Raises FileNotAllowed or FileTooBig."""
    if not data:
        raise FileNotAllowed("The file is empty.")
    if len(data) > MAX_FILE_BYTES:
        raise FileTooBig(f"Files can be up to {MAX_FILE_BYTES // 1024**2} MB.")

    content_type = next(
        (kind for start, kind in SIGNATURES.items() if data.startswith(start)), None
    )
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        content_type = "image/webp"
    if content_type is not None:
        if content_type.startswith("image/") and len(data) > MAX_IMAGE_BYTES:
            raise FileTooBig(f"Images can be up to {MAX_IMAGE_BYTES // 1024**2} MB.")
        if content_type == PDF:
            try:
                await count_pages(data)
            except UnreadablePdf as e:
                raise FileNotAllowed(f"Bean can't open this file. {e}") from None
        return content_type

    try:
        text = data.decode()
    except UnicodeDecodeError:
        text = "\0"
    if "\0" in text:
        raise FileNotAllowed("Bean can open images, PDFs and text files.")
    return TEXT


async def save(
    sessions: Sessions,
    storage: StorageClient,
    user_id: UUID,
    filename: str | None,
    data: bytes,
) -> Artifact:
    """Store a file this user uploaded. Raises FileNotAllowed, FileTooBig or StorageError."""
    content_type = await check_file(data)
    artifact = Artifact(
        kind="upload",
        storage_key=f"{user_id}/{uuid4()}",
        filename=clean_filename(filename),
        content_type=content_type,
        size=len(data),
    )
    await storage.upload(artifact.storage_key, BytesIO(data))
    try:
        async with sessions.begin() as session:
            session.add(artifact)
            await session.flush()
            session.add(UserArtifact(artifact_id=artifact.id, user_id=user_id))
    except BaseException:
        # Without its rows nothing would ever find the stored file again.
        try:
            await storage.delete(artifact.storage_key)
        except StorageError:
            logger.exception("left a file behind in storage: %s", artifact.storage_key)
        raise
    return artifact


async def require(
    session: AsyncSession, user_id: UUID, artifact_ids: list[UUID]
) -> list[Artifact]:
    """This user's files, in the order asked for. Raises ArtifactNotFound if any isn't theirs."""
    if not artifact_ids:
        return []
    rows = await session.scalars(
        select(Artifact)
        .join(UserArtifact)
        .where(Artifact.id.in_(artifact_ids), UserArtifact.user_id == user_id)
    )
    found = {a.id: a for a in rows}
    missing = [id for id in artifact_ids if id not in found]
    if missing:
        raise ArtifactNotFound(missing)
    return [found[id] for id in dict.fromkeys(artifact_ids)]


async def in_conversation(
    session: AsyncSession, conversation_id: UUID
) -> dict[UUID, Artifact]:
    """Every file attached to a message in this conversation, by id."""
    rows = await session.scalars(
        select(Artifact)
        .join(MessageArtifact)
        .join(Message, Message.id == MessageArtifact.message_id)
        .where(Message.conversation_id == conversation_id)
        .distinct()
    )
    return {a.id: a for a in rows}
