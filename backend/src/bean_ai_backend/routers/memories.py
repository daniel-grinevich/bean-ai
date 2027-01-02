"""See and take back what bean remembers about you."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Response

from ..core.auth import CurrentUserDep
from ..core.database import SessionsDep
from ..models.memories import PersonalMemory
from ..schemas.memories import EarlierWording, MemoryFact, MemoryList, MemoryNote
from ..services.memory import memories as service
from ..services.memory.history import History, load_history

router = APIRouter()


def _fact(memory: PersonalMemory, history: History) -> MemoryFact:
    earlier = [
        EarlierWording(
            content=e.fact.content, reason=e.link.reason, replaced_at=e.link.replaced_at
        )
        for e in history.before(memory.id)
    ]
    return MemoryFact(
        id=memory.id, content=memory.content, ends_on=memory.ends_on, earlier=earlier
    )


@router.get("/memories")
async def list_memories(user: CurrentUserDep, sessions: SessionsDep) -> MemoryList:
    async with sessions.begin() as session:
        kept = await service.load(session, user.id)
        declined = await service.declined(session, user.id)
        expired = await service.expired(session, user.id)
        history = await load_history(session, user.id)
        return MemoryList(
            user=[_fact(m, history) for m in kept.user],
            work=[MemoryNote.model_validate(m) for m in kept.work],
            declined=[_fact(m, history) for m in declined],
            expired=[_fact(m, history) for m in expired],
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


@router.post("/memories/{memory_id}/undo", status_code=204)
async def undo_merge(
    memory_id: UUID, user: CurrentUserDep, sessions: SessionsDep
) -> Response:
    """Bring back the facts that this one replaced."""
    try:
        async with sessions.begin() as session:
            found = await service.undo(session, user.id, memory_id)
    except service.MemoryFull as e:
        raise HTTPException(
            status_code=409,
            detail="There isn't enough room for the earlier facts. Delete something first.",
        ) from e
    if not found:
        raise HTTPException(status_code=404, detail="Memory not found")
    return Response(status_code=204)
