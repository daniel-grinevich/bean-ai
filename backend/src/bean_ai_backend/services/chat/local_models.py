"""Which of our local models the GPUs run, are loading, and can switch to."""

import logging
from dataclasses import dataclass, field

from ...core.config import model_registry
from ...lib.vllm import VllmClient, VllmError
from ...lib.vllm.client import LOADED_TIMEOUT_SECONDS

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Gpus:
    """Ids from models.yaml. The defaults mean offline."""

    running: str | None = None
    loading: str | None = None
    loading_seconds: int = 0
    switchable: list[str] = field(default_factory=list[str])


async def gpus(vllm: VllmClient | None) -> Gpus:
    """Fails closed: if vLLM doesn't answer, no local model is offered."""
    if vllm is None:
        return Gpus()
    try:
        now = await vllm.status(timeout=LOADED_TIMEOUT_SECONDS)
    except VllmError as e:
        logger.warning("Local models are marked unavailable: %s", e)
        return Gpus()
    ids = {m.model: m.id for m in model_registry.enabled() if m.provider == "vllm"}
    for name in (now.running, now.loading):
        if name and name not in ids:
            logger.warning(
                "vLLM has %s, which isn't an enabled model in models.yaml", name
            )
    return Gpus(
        running=ids.get(now.running) if now.running else None,
        loading=ids.get(now.loading) if now.loading else None,
        loading_seconds=now.loading_seconds,
        switchable=[ids[name] for name in now.models if name in ids],
    )
