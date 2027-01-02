"""Deletes uploads that no message uses: never sent, or from a deleted chat.

Run it once a day: `uv run python -m bean_ai_backend.services.artifacts.cleanup`. It exits with 1 if
anything couldn't be deleted; those files are tried again next time.
"""

import asyncio
import logging
import sys

from sqlalchemy import delete, func, select

from ...core.config import settings
from ...core.database import Sessions, make_sessions, open_engine
from ...core.logs import setup_logging
from ...lib.storage import StorageClient, StorageError
from ...models.artifact import Artifact, MessageArtifact
from .constants import UNUSED_FILE_AGE

logger = logging.getLogger(__name__)


async def delete_unused(sessions: Sessions, storage: StorageClient) -> tuple[int, int]:
    """How many files were deleted, and how many couldn't be."""
    unused = (
        # Files agents make can matter without being in a message.
        Artifact.kind == "upload",
        Artifact.created_at < func.now() - UNUSED_FILE_AGE,
        ~select(MessageArtifact)
        .where(MessageArtifact.artifact_id == Artifact.id)
        .exists(),
    )
    async with sessions.begin() as session:
        ids = (await session.scalars(select(Artifact.id).where(*unused))).all()

    deleted = failed = 0
    for id in ids:
        try:
            # The row goes only if the file does, so a failure leaves both for next time.
            async with sessions.begin() as session:
                key = await session.scalar(
                    delete(Artifact)
                    .where(Artifact.id == id, *unused)
                    .returning(Artifact.storage_key)
                )
                if key is None:
                    continue  # attached to a message since the list was made
                await storage.delete(key)
        except StorageError:
            logger.exception("couldn't delete unused file %s", id)
            failed += 1
        else:
            deleted += 1
    return deleted, failed


async def run() -> int:
    storage = StorageClient.from_env()
    if storage is None:
        logger.error("STORAGE_URL is not set, so there are no files to clean up.")
        return 1
    async with open_engine(settings.database_url) as engine, storage:
        deleted, failed = await delete_unused(make_sessions(engine), storage)
    logger.info("Unused files: %s deleted, %s failed", deleted, failed)
    return 1 if failed else 0


if __name__ == "__main__":
    setup_logging(settings.environment)
    sys.exit(asyncio.run(run()))
