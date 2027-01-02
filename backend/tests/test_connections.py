import pytest

from bean_ai_backend.core.connections import Connections, open_connections

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def everything_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FORGEJO_URL", "https://forgejo.test")
    monkeypatch.setenv("FORGEJO_TOKEN", "bot")
    monkeypatch.setenv("FORGEJO_PERMS_TOKEN", "perms")
    monkeypatch.setenv("VLLM_URL", "http://vllm.test")


@pytest.mark.parametrize(
    "missing", ["FORGEJO_URL", "FORGEJO_TOKEN", "FORGEJO_PERMS_TOKEN"]
)
async def test_forgejo_needs_all_its_settings(
    everything_set: None, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    monkeypatch.setenv(missing, "")
    async with open_connections() as connections:
        assert connections.forgejo is None
        assert connections.vllm is not None


async def test_nothing_set_up_still_starts() -> None:
    async with open_connections() as connections:
        plugins = connections.plugins
        assert connections == Connections(
            forgejo=None, vllm=None, storage=None, plugins=plugins
        )


async def test_every_client_is_closed_at_the_end(everything_set: None) -> None:
    async with open_connections() as connections:
        assert connections.forgejo is not None and connections.vllm is not None
        clients = [
            connections.forgejo.bot,
            connections.forgejo.perms,
            connections.vllm,
        ]
        assert not any(c._http.is_closed for c in clients)
    assert all(c._http.is_closed for c in clients)
