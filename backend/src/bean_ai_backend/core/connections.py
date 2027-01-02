from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field, fields
from typing import Annotated

from fastapi import Depends, Request

from ..lib.forgejo import Forgejo
from ..lib.grinder import GrinderClient
from ..lib.oidc import IdTokenChecker
from ..lib.plugins import Plugins
from ..lib.prometheus import PrometheusClient
from ..lib.storage import StorageClient
from ..lib.vllm import VllmClient


# To add a system: a slot here, and its from_env() in open_connections. The loop does the rest.
# Its client needs from_env(), __aenter__ and __aexit__, like VllmClient.
@dataclass(frozen=True)
class Connections:
    forgejo: Forgejo | None
    vllm: VllmClient | None
    storage: StorageClient | None
    prometheus: PrometheusClient | None = None
    grinder: GrinderClient | None = None
    # Checks the login token. None: the proxy's headers are trusted alone (core/auth.py).
    oidc: IdTokenChecker | None = None
    plugins: Plugins = field(default_factory=Plugins)


@asynccontextmanager
async def open_connections() -> AsyncIterator[Connections]:

    connections = Connections(
        forgejo=Forgejo.from_env(),
        vllm=VllmClient.from_env(),
        storage=StorageClient.from_env(),
        prometheus=PrometheusClient.from_env(),
        grinder=GrinderClient.from_env(),
        oidc=IdTokenChecker.from_env(),
        # A broken plugin stops the server here.
        plugins=Plugins.from_env(),
    )

    async with AsyncExitStack() as stack:
        for slot in fields(connections):
            client = getattr(connections, slot.name)
            if client is not None:
                await stack.enter_async_context(client)
        yield connections


def get_connections(request: Request) -> Connections:
    return request.app.state.connections


ConnectionsDep = Annotated[Connections, Depends(get_connections)]
