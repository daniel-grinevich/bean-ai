"""Grinder, our embeddings service: turns text into vectors that are close when the meaning is.

It runs in the cluster but passes the text on to OpenRouter, so what goes in here leaves our machines.
"""

import logging
import math
from collections.abc import Iterator, Sequence
from typing import Self

import httpx
from pydantic import BaseModel, ValidationError

from .config import GrinderSettings
from .constants import DIMENSIONS, MAX_CHARS, MAX_TEXTS, MODEL, TIMEOUT_SECONDS

logger = logging.getLogger("bean")


class GrinderError(RuntimeError):
    pass


class _Embedding(BaseModel):
    index: int
    embedding: list[float]


class _Answer(BaseModel):
    data: list[_Embedding]


class GrinderClient:
    # Vectors can only be compared with others of the same name.
    name = f"{MODEL}:{DIMENSIONS}"

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url,
            timeout=TIMEOUT_SECONDS,
            headers={
                "Authorization": f"Bearer {api_key}",
                "X-AGENT-SURFACE": "bean",
                "X-AGENT-ID": "history-search",
            },
            transport=transport,
        )

    @classmethod
    def from_env(cls) -> Self | None:
        """None unless GRINDER_URL and GRINDER_API_KEY are both set."""
        settings = GrinderSettings()
        if settings.url and settings.api_key:
            return cls(settings.url, settings.api_key)
        if settings.url or settings.api_key:
            logger.warning(
                "Search by meaning is off: GRINDER_URL and GRINDER_API_KEY must both be set."
            )
        return None

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """One vector of length 1 per text, in the same order. Raises GrinderError."""
        return [
            vector for batch in _batches(texts) for vector in await self._send(batch)
        ]

    async def _send(self, texts: list[str]) -> list[list[float]]:
        try:
            res = await self._http.post(
                "/v1/embed",
                json={"model": MODEL, "input": texts, "dimensions": DIMENSIONS},
            )
            res.raise_for_status()
            data = _Answer.model_validate_json(res.content).data
        except httpx.HTTPStatusError as e:
            # Without the body: an error could repeat what was sent.
            raise GrinderError(f"grinder answered {e.response.status_code}") from e
        except httpx.HTTPError as e:
            raise GrinderError(f"grinder didn't answer: {type(e).__name__}") from e
        except ValidationError as e:
            raise GrinderError("grinder sent something unexpected") from e
        data.sort(key=lambda d: d.index)
        if [d.index for d in data] != list(range(len(texts))) or any(
            len(d.embedding) != DIMENSIONS for d in data
        ):
            raise GrinderError("grinder sent the wrong number of vectors or numbers")
        return [_unit(d.embedding) for d in data]

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()


def _batches(texts: Sequence[str]) -> Iterator[list[str]]:
    batch: list[str] = []
    size = 0
    for text in texts:
        if batch and (len(batch) == MAX_TEXTS or size + len(text) > MAX_CHARS):
            yield batch
            batch, size = [], 0
        batch.append(text)
        size += len(text)
    if batch:
        yield batch


def _unit(vector: list[float]) -> list[float]:
    length = math.hypot(*vector)
    if not math.isfinite(length) or length == 0:
        raise GrinderError("grinder sent an unusable vector")
    return [v / length for v in vector]
