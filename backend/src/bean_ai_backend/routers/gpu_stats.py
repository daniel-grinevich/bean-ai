"""Temperatures and speed of the GPUs."""

import logging

from fastapi import APIRouter, HTTPException

from ..core.connections import ConnectionsDep
from ..lib.prometheus import PrometheusError
from ..schemas.gpu_stats import GpuStats
from ..services.gpus.stats import gpu_stats

logger = logging.getLogger("bean")
router = APIRouter()


@router.get("/gpu-stats")
async def get_stats(connections: ConnectionsDep) -> GpuStats:
    if connections.prometheus is None:
        raise HTTPException(
            status_code=503, detail="GPU readings aren't set up: no PROMETHEUS_URL."
        )
    try:
        return await gpu_stats(connections.prometheus)
    except* PrometheusError as errors:
        logger.error("no GPU readings: %s", errors.exceptions[0])
    raise HTTPException(status_code=503, detail="The GPU readings aren't answering.")
