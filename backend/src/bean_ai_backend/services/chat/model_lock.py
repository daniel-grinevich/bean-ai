"""One person at a time picks which local model the GPUs run. Everyone else can chat with it."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ...core.config import model_registry
from ...core.constants import MODEL_LOCK_DURATION
from ...core.database import Sessions
from ...lib.vllm import VllmClient, VllmError
from ...models.gpu_lock import GpuLock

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
    needs_load = await claim(sessions, user_id, model_id)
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


@asynccontextmanager
async def locked_gpu_row(sessions: Sessions) -> AsyncIterator[GpuLock]:
    """The gpu_lock row, held so nobody else can read it for update until the block ends.

    Leaving the block saves your changes and lets go of the row; an error saves nothing. Keep slow
    work out of the block: every other claim waits for it.
    """
    async with sessions.begin() as session:
        stmt = select(GpuLock).options(selectinload(GpuLock.holder)).with_for_update()
        yield (await session.scalars(stmt)).one()


async def claim(sessions: Sessions, user_id: UUID, model_id: str) -> bool:
    """Take the lock, or keep it for another MODEL_LOCK_DURATION. Returns whether the caller has to
    load the model: only if they hold the lock and it isn't the model that was loaded last.

    If someone else holds it with this same model, the caller is a guest and nothing changes.
    Raises ModelInUse if someone else holds it with another model.
    """
    async with locked_gpu_row(sessions) as lock:
        now = datetime.now(UTC)
        active = (
            lock.last_activity_at is not None
            and now - lock.last_activity_at < MODEL_LOCK_DURATION
        )
        if lock.holder is not None and lock.holder_id != user_id and active:
            if lock.model_id == model_id:
                return False
            raise ModelInUse(
                f"{lock.holder.forgejo_username or lock.holder.email} is using the GPUs with "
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
