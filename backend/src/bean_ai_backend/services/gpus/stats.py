"""How the GPUs are doing, from Prometheus. It measures every 30 seconds, so this is that old at most."""

import asyncio

from ...lib.prometheus import PrometheusClient, Series
from ...schemas.gpu_stats import GpuCard, GpuStats
from .constants import (
    CARD_INFO,
    CARD_METRICS,
    CARDS_QUERY,
    LAST_SPEED_QUERY,
)


async def gpu_stats(prometheus: PrometheusClient) -> GpuStats:
    """Raises PrometheusError."""
    async with asyncio.TaskGroup() as tasks:
        cards = tasks.create_task(prometheus.query(CARDS_QUERY))
        speed = tasks.create_task(prometheus.query(LAST_SPEED_QUERY))
    return GpuStats(
        cards=_cards(cards.result()),
        tokens_per_second=_latest(speed.result()),
    )


def _cards(series: list[Series]) -> list[GpuCard]:
    values: dict[tuple[str, str], float] = {
        (s.labels["uuid"], s.labels["__name__"]): s.value for s in series
    }
    cards = [
        GpuCard(
            index=int(s.labels["index"]),
            name=s.labels["name"],
            **{
                field: values.get((s.labels["uuid"], metric))
                for field, metric in CARD_METRICS.items()
            },
        )
        for s in series
        if s.labels["__name__"] == CARD_INFO
    ]
    return sorted(cards, key=lambda card: card.index)


def _latest(series: list[Series]) -> float | None:
    return series[0].value if series else None
