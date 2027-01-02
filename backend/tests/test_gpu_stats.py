from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from bean_ai_backend.core.connections import get_connections
from bean_ai_backend.lib.prometheus import PrometheusClient
from bean_ai_backend.main import app

CARD = {"uuid": "a", "instance": "servero7"}


def series(metric: str, value: str, **labels: str) -> dict:
    return {"metric": {"__name__": metric, **CARD, **labels}, "value": [1.0, value]}


def prometheus(up: bool = True, busy: bool = True) -> PrometheusClient:

    def answer(request: httpx.Request) -> httpx.Response:
        if not up:
            raise httpx.ConnectError("refused")
        query = request.url.params["query"]
        if "nvidia" in query:
            result = [
                series("nvidia_smi_gpu_info", "1", index="1", name="B", uuid="b"),
                series("nvidia_smi_gpu_info", "1", index="0", name="RTX 3060"),
                series("nvidia_smi_temperature_gpu", "46"),
                series("nvidia_smi_fan_speed_ratio", "0.41"),
            ]
        else:
            result = [{"metric": {}, "value": [1.0, "74.6"]}]
        return httpx.Response(200, json={"data": {"result": result if busy else []}})

    return PrometheusClient("http://prom.test", transport=httpx.MockTransport(answer))


def use(client: TestClient, monkeypatch: pytest.MonkeyPatch, prom) -> httpx.Response:
    connections = replace(app.state.connections, prometheus=prom)
    monkeypatch.setitem(app.dependency_overrides, get_connections, lambda: connections)
    return client.get("/api/gpu-stats")


def test_cards_and_speed(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    stats = use(client, monkeypatch, prometheus()).json()
    first, second = stats["cards"]
    assert (first["name"], first["celsius"], first["fan"]) == ("RTX 3060", 46, 0.41)
    assert first["watts"] is None
    assert second["index"] == 1 and second["celsius"] is None
    assert stats["tokens_per_second"] == 74.6


def test_nothing_measured_yet(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    stats = use(client, monkeypatch, prometheus(busy=False)).json()
    assert stats == {"cards": [], "tokens_per_second": None}


def test_prometheus_down_or_not_set_up(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog
) -> None:
    down = use(client, monkeypatch, prometheus(up=False))
    assert down.status_code == 503 and "aren't answering" in down.json()["detail"]
    assert "no GPU readings" in caplog.text
    missing = use(client, monkeypatch, None)
    assert missing.status_code == 503 and "set up" in missing.json()["detail"]
