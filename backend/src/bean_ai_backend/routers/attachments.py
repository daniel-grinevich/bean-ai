import logging
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, UploadFile

from ..core.auth import CurrentUserDep
from ..core.connections import ConnectionsDep
from ..core.database import SessionsDep
from ..lib.storage import StorageClient, StorageError
from ..schemas.attachments import Attachment
from ..services.artifacts import files as service
from ..services.artifacts.constants import MAX_FILE_BYTES

logger = logging.getLogger(__name__)

router = APIRouter()


def require_storage(connections: ConnectionsDep) -> StorageClient:
    if connections.storage is None:
        raise HTTPException(status_code=503, detail="File storage isn't set up")
    return connections.storage


# One file per request, so one bad file doesn't lose the others.
@router.post("/attachments", status_code=201)
async def upload_attachment(
    file: UploadFile,
    user: CurrentUserDep,
    sessions: SessionsDep,
    connections: ConnectionsDep,
) -> Attachment:
    storage = require_storage(connections)
    try:
        # One byte over the limit is enough to know it's too big.
        data = await file.read(MAX_FILE_BYTES + 1)
        artifact = await service.save(sessions, storage, user.id, file.filename, data)
    except service.FileTooBig as e:
        raise HTTPException(status_code=413, detail=str(e)) from None
    except service.FileNotAllowed as e:
        raise HTTPException(status_code=415, detail=str(e)) from None
    except StorageError:
        logger.exception("storing an upload failed")
        raise HTTPException(
            status_code=503, detail="Couldn't store the file. Try again."
        ) from None
    return Attachment.model_validate(artifact)


@router.get("/attachments/{artifact_id}")
async def get_attachment(
    artifact_id: UUID,
    user: CurrentUserDep,
    sessions: SessionsDep,
    connections: ConnectionsDep,
) -> Response:
    storage = require_storage(connections)
    try:
        async with sessions.begin() as session:
            [artifact] = await service.require(session, user.id, [artifact_id])
        data = await storage.download(artifact.storage_key)
    except service.ArtifactNotFound:
        raise HTTPException(status_code=404, detail="File not found") from None
    except StorageError:
        logger.exception("reading attachment %s failed", artifact_id)
        raise HTTPException(
            status_code=503, detail="Couldn't read the file. Try again."
        ) from None
    return Response(
        data,
        media_type=artifact.content_type,
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(artifact.filename)}",
            "Cache-Control": "private, max-age=3600",
            # The browser must not guess another type, like HTML, for a text file.
            "X-Content-Type-Options": "nosniff",
        },
    )
