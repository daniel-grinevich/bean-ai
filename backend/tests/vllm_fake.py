import json

import httpx

from bean_ai_backend.lib.vllm import VllmClient


def vllm_running(model: str | None) -> VllmClient:
    """A client for a pretend vLLM. None: it's down."""

    def answer(request: httpx.Request) -> httpx.Response:
        if model is None:
            raise httpx.ConnectError("refused")
        return httpx.Response(200, json={"data": [{"id": model}]})

    return VllmClient("http://vllm.test", transport=httpx.MockTransport(answer))


class FakeSwitcher:
    """A pretend vLLM with the switcher from rainbow-road next to it."""

    def __init__(self, running: str, *models: str) -> None:
        self.running: str | None = running
        self.loading: str | None = None
        self.seconds = 0
        self.models = [running, *models]

    def answer(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/switch":
            if self.loading:
                return httpx.Response(409, json={})
            self.loading = json.loads(request.content)["model"]
            self.running = None
        return httpx.Response(
            200,
            json={
                "running": self.running,
                "loading": self.loading,
                "loading_seconds": self.seconds,
                "error": None,
                "models": self.models,
            },
        )

    def finish(self, running: str) -> None:
        self.running, self.loading = running, None

    def client(self) -> VllmClient:
        return VllmClient(
            "http://vllm.test",
            control_url="http://switcher.test",
            transport=httpx.MockTransport(self.answer),
        )
