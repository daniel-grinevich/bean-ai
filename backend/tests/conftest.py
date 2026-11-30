import pytest
from fastapi.testclient import TestClient
from pydantic_ai import models

from bean_ai_backend.agent.factory import get_agent
from bean_ai_backend.config import settings

# Tests never send traces, even with OTEL_EXPORTER_OTLP_ENDPOINT in the shell or backend/.env.
# This runs before any test module imports bean_ai_backend.main, which is where tracing is set up.
settings.otel_exporter_otlp_endpoint = ""
# Tests never reach a real model; anything that tries fails loudly.
models.ALLOW_MODEL_REQUESTS = False


@pytest.fixture(autouse=True)
def no_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start every test with no API keys or Forgejo settings (ignoring any local .env) and no cached agents."""
    monkeypatch.setattr(settings, "anthropic_api_key", "")
    monkeypatch.setattr(settings, "open_router_key", "")
    monkeypatch.setattr(settings, "forgejo_url", "")
    monkeypatch.setattr(settings, "forgejo_token", "")
    monkeypatch.setattr(settings, "forgejo_perms_token", "")
    get_agent.cache_clear()
    yield
    get_agent.cache_clear()


@pytest.fixture
def client() -> TestClient:
    from bean_ai_backend.main import app

    return TestClient(app)
