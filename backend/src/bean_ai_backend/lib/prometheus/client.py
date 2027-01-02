import math
from typing import Self

import httpx
from pydantic import BaseModel, ValidationError

from .config import PrometheusSettings

TIMEOUT_SECONDS = 5.0

# Prometheus sends (unix time, value as text).
Sample = tuple[float, str]


class PrometheusError(RuntimeError):
    pass


class _Series(BaseModel):
    metric: dict[str, str]
    value: Sample


class _Data(BaseModel):
    result: list[_Series]


class _Answer(BaseModel):
    data: _Data


class Series(BaseModel):
    labels: dict[str, str]
    value: float


class PrometheusClient:
    def __init__(
        self, base_url: str, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=TIMEOUT_SECONDS, transport=transport
        )

    @classmethod
    def from_env(cls) -> Self | None:
        """None if PROMETHEUS_URL isn't set."""
        url = PrometheusSettings().url
        return cls(url) if url else None

    async def query(self, promql: str) -> list[Series]:
        """The value of each series now, without the ones that aren't a number. Raises PrometheusError."""
        try:
            res = await self._http.get("/api/v1/query", params={"query": promql})
            res.raise_for_status()
            result = _Answer.model_validate_json(res.content).data.result
        except (httpx.HTTPError, ValidationError) as e:
            raise PrometheusError(f"Prometheus didn't answer: {e!r}") from e
        return [
            Series(labels=series.metric, value=value)
            for series in result
            if math.isfinite(value := float(series.value[1]))
        ]

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()
