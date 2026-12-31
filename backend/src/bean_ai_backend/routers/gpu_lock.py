"""See, take and give up the lock on the GPUs, and switch their model. Chatting with a local model also takes it."""

from fastapi import APIRouter, HTTPException

from ..core.auth import CurrentUserDep
from ..core.connections import ConnectionsDep
from ..core.database import SessionsDep
from ..schemas.gpu_lock import GpuLockStatus, SwitchRequest
from ..services.chat.local_models import gpus
from ..services.chat.model_lock import (
    ModelInUse,
    ModelUnavailable,
    release,
    status,
    switch_model,
    take,
)

router = APIRouter()


@router.get("/gpu-lock")
async def get_lock(
    user: CurrentUserDep, sessions: SessionsDep, connections: ConnectionsDep
) -> GpuLockStatus:
    return await status(sessions, user.id, await gpus(connections.vllm))


@router.post("/gpu-lock")
async def take_lock(
    user: CurrentUserDep, sessions: SessionsDep, connections: ConnectionsDep
) -> GpuLockStatus:
    now = await gpus(connections.vllm)
    if now.running is None:
        raise HTTPException(status_code=503, detail="The GPUs aren't answering.")
    try:
        await take(sessions, user.id, now.running)
    except ModelInUse as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    return await status(sessions, user.id, now)


@router.delete("/gpu-lock")
async def release_lock(
    user: CurrentUserDep, sessions: SessionsDep, connections: ConnectionsDep
) -> GpuLockStatus:
    """Does nothing if you don't hold it."""
    await release(sessions, user.id)
    return await status(sessions, user.id, await gpus(connections.vllm))


@router.post("/gpu-lock/switch", status_code=202)
async def switch(
    body: SwitchRequest,
    user: CurrentUserDep,
    sessions: SessionsDep,
    connections: ConnectionsDep,
) -> GpuLockStatus:
    """Start loading another local model. Takes the lock if it's free. Poll GET until `switching`
    is null; `model_id` then says what runs, which is the old model if the new one didn't start."""
    try:
        await switch_model(sessions, connections.vllm, user.id, body.model_id)
    except ModelInUse as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    except ModelUnavailable as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    return await status(sessions, user.id, await gpus(connections.vllm))
