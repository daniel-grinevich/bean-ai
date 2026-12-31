"""One person at a time picks which local model the GPUs run. Everyone else can chat with it."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ...core.config import model_registry
from ...core.constants import MODEL_LOCK_DURATION, MODEL_SWITCH_DURATION
from ...core.database import Sessions
from ...lib.vllm import VllmClient, VllmError
from ...models.gpu_lock import GpuLock
from ...models.user import User
from ...schemas.gpu_lock import GpuLockHolder, GpuLockStatus, ModelSwitch
from .local_models import Gpus, gpus

logger = logging.getLogger(__name__)


class ModelInUse(RuntimeError):
    """Someone else holds the GPUs with another model. The message is shown to the user as-is."""


class ModelUnavailable(RuntimeError):
    """The local model isn't running. The message is shown to the user as-is."""


async def get_or_lock_model(
    sessions: Sessions, vllm: VllmClient | None, user_id: UUID, requested: str | None
) -> str:
    """The model id this turn runs on: the requested one, or the default.

    Never swaps in another model. If a local model can't be used this raises ModelInUse or
    ModelUnavailable, so a chat meant to stay at home can't end up at a cloud provider.
    """
    model_id = requested or model_registry.default
    entry = model_registry.get(model_id)
    if entry is None:
        raise ValueError(f"Unknown model {model_id!r}")
    if entry.provider != "vllm":
        return model_id

    if vllm is None:
        raise ModelUnavailable(
            f"VLLM_URL is not set, so Bean can't reach {entry.label}."
        )
    if vllm.can_switch:
        # Ask first: during a switch the row already names the new model, but nothing runs yet.
        now = await gpus(vllm)
        if now.running != model_id:
            raise ModelUnavailable(_why_unavailable(now, entry.label))
    needs_load = await claim(sessions, user_id, model_id, running=vllm.can_switch)
    if not needs_load:
        return model_id
    try:
        # Outside the claim, so nobody waits on the row while this runs.
        await vllm.load(entry.model)
    except Exception as e:
        await forget_model(sessions, model_id)
        if isinstance(e, VllmError):
            logger.warning("Can't use local model %s: %s", model_id, e)
            raise ModelUnavailable(f"{entry.label} isn't running right now.") from e
        raise
    return model_id


def _label(model_id: str) -> str:
    entry = model_registry.get(model_id)
    return entry.label if entry else model_id


def _why_unavailable(now: Gpus, wanted: str) -> str:
    if now.loading:
        return (
            f"The GPUs are loading {_label(now.loading)}, so local models can't be used yet. "
            "Pick a cloud model, or try again in a minute."
        )
    if now.running:
        return f"{wanted} isn't loaded. The GPUs are running {_label(now.running)}."
    return "The GPUs aren't answering."


async def switch_model(
    sessions: Sessions, vllm: VllmClient | None, user_id: UUID, model_id: str
) -> None:
    """Take the lock and start loading `model_id`. Returns while it loads.

    Raises ModelInUse if someone else holds the lock, ModelUnavailable if it can't switch.
    """
    now = await gpus(vllm)
    entry = model_registry.get(model_id)
    if vllm is None or now.running is None:
        raise ModelUnavailable(_why_unavailable(now, _label(model_id)))
    if entry is None or model_id not in now.switchable:
        raise ModelUnavailable(f"The GPUs can't switch to {_label(model_id)}.")
    # Before the switch, so two people can't both start one.
    await take(sessions, user_id, now.running)
    if now.running == model_id:
        return
    logger.info("Switching the GPUs from %s to %s", now.running, model_id)
    try:
        await vllm.switch(entry.model)
    except VllmError as e:
        logger.warning("Couldn't switch to %s: %s", model_id, e)
        raise ModelUnavailable(f"Couldn't switch to {entry.label}.") from e
    await take(sessions, user_id, model_id)


@asynccontextmanager
async def locked_gpu_row(sessions: Sessions) -> AsyncIterator[GpuLock]:
    """The gpu_lock row, held so nobody else can read it for update until the block ends.

    Leaving the block saves your changes and lets go of the row; an error saves nothing. Keep slow
    work out of the block: every other claim waits for it.
    """
    async with sessions.begin() as session:
        stmt = select(GpuLock).options(selectinload(GpuLock.holder)).with_for_update()
        yield (await session.scalars(stmt)).one()


def active_holder(lock: GpuLock, now: datetime) -> tuple[User, timedelta] | None:
    """Who holds the lock and for how much longer. None: it's free, or the holder went idle."""
    if lock.holder is None or lock.last_activity_at is None:
        return None
    left = lock.last_activity_at + MODEL_LOCK_DURATION - now
    return (lock.holder, left) if left > timedelta() else None


def _name(user: User) -> str:
    return user.forgejo_username or user.email


async def status(sessions: Sessions, user_id: UUID, now: Gpus) -> GpuLockStatus:
    """What `user_id` sees."""
    async with sessions() as session:
        stmt = select(GpuLock).options(selectinload(GpuLock.holder))
        lock = (await session.scalars(stmt)).one()
    held = active_holder(lock, datetime.now(UTC))
    return GpuLockStatus(
        online=now.running is not None,
        model_id=now.running,
        holder=GpuLockHolder(name=_name(held[0]), is_you=held[0].id == user_id)
        if held
        else None,
        seconds_left=int(held[1].total_seconds()) if held else None,
        switching=ModelSwitch(
            model_id=now.loading,
            seconds_left=max(
                0, int(MODEL_SWITCH_DURATION.total_seconds()) - now.loading_seconds
            ),
        )
        if now.loading
        else None,
        switchable=now.switchable,
    )


async def take(sessions: Sessions, user_id: UUID, running: str) -> None:
    """Take the lock, or renew it, without changing the model. `running` is what vLLM runs now.

    Raises ModelInUse if someone else holds it, also with this same model.
    """
    async with locked_gpu_row(sessions) as lock:
        now = datetime.now(UTC)
        held = active_holder(lock, now)
        if held and held[0].id != user_id:
            raise ModelInUse(f"{_name(held[0])} has the GPUs right now.")
        lock.holder_id = user_id
        lock.model_id = running
        lock.last_activity_at = now


async def release(sessions: Sessions, user_id: UUID) -> None:
    """Free the lock if `user_id` holds it. The model stays loaded."""
    async with locked_gpu_row(sessions) as lock:
        if lock.holder_id == user_id:
            lock.holder_id = None


async def claim(
    sessions: Sessions, user_id: UUID, model_id: str, *, running: bool = False
) -> bool:
    """Take the lock, or keep it for another MODEL_LOCK_DURATION. Returns whether the caller has to
    load the model: only if they hold the lock and it isn't the model that was loaded last.

    If someone else holds it with this same model, the caller is a guest and nothing changes.
    Raises ModelInUse if someone else holds it with another model.

    `running`: you just saw vLLM run this model, so correct the row if it says something else. It
    does after a switch that failed and went back.
    """
    async with locked_gpu_row(sessions) as lock:
        if running:
            lock.model_id = model_id
        now = datetime.now(UTC)
        held = active_holder(lock, now)
        if held and held[0].id != user_id:
            if lock.model_id == model_id:
                return False
            raise ModelInUse(
                f"{_name(held[0])} is using the GPUs with "
                f"{lock.model_id}. Pick that model, or try again once they've been idle for "
                f"{MODEL_LOCK_DURATION.seconds // 60} minutes."
            )

        needs_load = lock.model_id != model_id
        lock.holder_id = user_id
        lock.model_id = model_id
        lock.last_activity_at = now
        return needs_load


async def forget_model(sessions: Sessions, model_id: str) -> None:
    """Call when `model_id` turns out not to be running. Frees the lock and clears the model, so
    the next person to ask for it loads it. Does nothing if the row has moved on to another model.
    """
    async with locked_gpu_row(sessions) as lock:
        if lock.model_id == model_id:
            lock.holder_id = None
            lock.model_id = None
