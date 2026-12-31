from typing import Self

import httpx
from pydantic import BaseModel, ValidationError

from .config import VllmSettings

TIMEOUT_SECONDS = 15.0
# Listing models waits for this, so the model picker doesn't hang when vLLM is down.
LOADED_TIMEOUT_SECONDS = 2.0


class VllmError(RuntimeError):
    """vLLM can't run the model that was asked for."""


class VllmUnreachable(VllmError):
    pass


class ModelNotLoaded(VllmError):
    pass


class _Model(BaseModel):
    id: str


class _ModelList(BaseModel):
    data: list[_Model]


class ServerStatus(BaseModel):
    """Which model runs, by --served-model-name. Both None: vLLM runs nothing."""

    running: str | None
    loading: str | None = None
    loading_seconds: int = 0
    # What it can switch to. Empty: it can't switch.
    models: list[str] = []


class VllmClient:
    """Controls the vLLM server. Chatting with its model goes through agents/factory.py instead."""

    def __init__(
        self,
        base_url: str,
        *,
        control_url: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=TIMEOUT_SECONDS, transport=transport
        )
        # The switcher in rainbow-road's vllm/switcher.py.
        self._control = (
            httpx.AsyncClient(
                base_url=control_url, timeout=TIMEOUT_SECONDS, transport=transport
            )
            if control_url
            else None
        )

    @property
    def can_switch(self) -> bool:
        return self._control is not None

    @classmethod
    def from_env(cls) -> Self | None:
        """None if VLLM_URL isn't set."""
        settings = VllmSettings()
        if not settings.url:
            return None
        return cls(settings.url, control_url=settings.control_url or None)

    async def status(self, timeout: float = TIMEOUT_SECONDS) -> ServerStatus:
        """What runs and what is loading. Raises VllmUnreachable."""
        if self._control is None:
            loaded = await self.loaded(timeout)
            return ServerStatus(running=loaded[0] if loaded else None)
        try:
            res = await self._control.get("/status", timeout=timeout)
            res.raise_for_status()
            return ServerStatus.model_validate_json(res.content)
        except (httpx.HTTPError, ValidationError) as e:
            raise VllmUnreachable(f"The vLLM switcher didn't answer: {e!r}") from e

    async def switch(self, model: str) -> None:
        """Start changing to `model`. Returns at once; status() says when it runs. This stops the
        running model, so replies in progress are cut off. Raises VllmError if it won't.
        """
        if self._control is None:
            raise VllmError("VLLM_CONTROL_URL is not set, so Bean can't switch models.")
        try:
            res = await self._control.post("/switch", json={"model": model})
        except httpx.HTTPError as e:
            raise VllmUnreachable(f"The vLLM switcher didn't answer: {e!r}") from e
        if res.is_error:
            raise VllmError(f"The vLLM switcher refused {model!r}: {res.status_code}")

    async def loaded(self, timeout: float = TIMEOUT_SECONDS) -> list[str]:
        """What vLLM is running right now, by --served-model-name. Raises VllmUnreachable."""
        try:
            res = await self._http.get("/v1/models", timeout=timeout)
            res.raise_for_status()
            return [m.id for m in _ModelList.model_validate_json(res.content).data]
        except (httpx.HTTPError, ValidationError) as e:
            raise VllmUnreachable(f"vLLM didn't answer: {e!r}") from e

    async def load(self, model: str) -> None:
        """Returns once vLLM is running `model`, its --served-model-name. Raises VllmError if not.

        It never switches by itself, because that stops everyone's chat: see switch().
        """
        loaded = await self.loaded()
        if model not in loaded:
            raise ModelNotLoaded(f"vLLM is running {loaded}, not {model!r}")

    async def aclose(self) -> None:
        await self._http.aclose()
        if self._control is not None:
            await self._control.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()
