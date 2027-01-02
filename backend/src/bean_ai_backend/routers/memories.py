"""See and take back what bean remembers about you."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Response

from ..core.auth import CurrentUserDep
from ..core.database import SessionsDep
from ..schemas.memories import MemoryList, MemoryNote
from ..services.memory import memories as service

router = APIRouter()


@router.get("/memories")
async def list_memories(user: CurrentUserDep, sessions: SessionsDep) -> MemoryList:
    async with sessions.begin() as session:
        kept = await service.load(session, user.id)
        declined = await service.declined(session, user.id)
        return MemoryList(
            user=[MemoryNote.model_validate(m) for m in kept.user],
            work=[MemoryNote.model_validate(m) for m in kept.work],
            declined=[MemoryNote.model_validate(m) for m in declined],
        )


@router.delete("/memories/{memory_id}", status_code=204)
async def delete_memory(
    memory_id: UUID, user: CurrentUserDep, sessions: SessionsDep
) -> Response:
    async with sessions.begin() as session:
        found = await service.forget(session, user.id, memory_id)
    if not found:
        raise HTTPException(status_code=404, detail="Memory not found")
    return Response(status_code=204)


@router.post("/memories/{memory_id}/decline", status_code=204)
async def decline(
    memory_id: UUID, user: CurrentUserDep, sessions: SessionsDep
) -> Response:
    async with sessions.begin() as session:
        found = await service.decline(session, user.id, memory_id)
    if not found:
        raise HTTPException(status_code=404, detail="Memory not found")
    return Response(status_code=204)
