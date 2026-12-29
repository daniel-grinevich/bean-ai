from typing import Self

import httpx

from .config import VllmSettings

TIMEOUT_SECONDS = 15.0


class VllmError(RuntimeError):
    """vLLM can't run the model that was asked for."""


class VllmUnreachable(VllmError):
    pass


class ModelNotLoaded(VllmError):
    pass


class VllmClient:
    """Controls the vLLM server. Chatting with its model goes through agents/factory.py instead."""

    def __init__(
        self, base_url: str, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=TIMEOUT_SECONDS, transport=transport
        )

    @classmethod
    def from_env(cls) -> Self | None:
        """None if VLLM_URL isn't set."""
        url = VllmSettings().url
        return cls(url) if url else None

    async def load(self, model: str) -> None:
        """Returns once vLLM is running `model`, its --served-model-name. Raises VllmError if not.

        It can't switch models yet: a model that isn't already loaded raises ModelNotLoaded.
        """
        try:
            res = await self._http.get("/v1/models")
            res.raise_for_status()
        except httpx.HTTPError as e:
            raise VllmUnreachable(f"vLLM didn't answer: {e!r}") from e
        loaded = [m["id"] for m in res.json()["data"]]
        if model not in loaded:
            # TODO: put the loaded model to sleep and wake this one (rainbow-road PR #61).
            raise ModelNotLoaded(f"vLLM is running {loaded}, not {model!r}")

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()
