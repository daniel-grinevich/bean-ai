import gc
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import exc as sa_exc

from .core.auth import admin_user, current_user
from .core.config import settings
from .core.connections import open_connections
from .core.database import make_sessions, open_engine
from .core.logs import RequestLogs, setup_logging
from .core.migrate import migrate
from .core.observability import setup_tracing
from .lib.temporal import TemporalSettings
from .routers import (
    admin,
    agents,
    attachments,
    chat,
    conversations,
    gpu_lock,
    gpu_stats,
    health,
    memories,
    users,
)
from .services.access.connections import NewConnection, ensure_connections

setup_logging(settings.environment)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    if not settings.database_url:
        raise RuntimeError(
            "DATABASE_URL is not set: bean keeps users and conversations in Postgres"
        )
    # Fails closed: an unreachable database or a failed migration stops the server from starting.
    async with (
        open_engine(settings.database_url) as engine,
        open_connections() as connections,
    ):
        await migrate(engine)
        sessions = app.state.sessions = make_sessions(engine)
        # So admins can grant them. Nobody has a new one until then.
        async with sessions.begin() as session:
            await ensure_connections(
                session,
                [
                    NewConnection(m.name, m.description, "tools", m.type, m.auth)
                    for m in connections.plugins.manifests()
                ],
            )
        if not TemporalSettings().address:
            # Fails open: everything but the nightly jobs works without Temporal.
            logger.warning("Background jobs are off: TEMPORAL_ADDRESS is not set.")
        app.state.connections = connections
        # A full garbage collection stops everything, and most of what it checks is code loaded at
        # startup. Frozen objects are skipped.
        gc.freeze()
        yield
        gc.unfreeze()


app = FastAPI(title="Bean AI", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
# Added last, so it's the outermost and sees every request.
app.add_middleware(RequestLogs)


# TimeoutError: no pooled connection was free in time.
@app.exception_handler(sa_exc.OperationalError)
@app.exception_handler(sa_exc.TimeoutError)
async def database_unavailable(request: Request, exc: Exception) -> JSONResponse:
    logger.error(
        "database unavailable for %s %s: %s", request.method, request.url.path, exc
    )
    return JSONResponse(status_code=503, content={"detail": "Database unavailable"})


logged_in = [Depends(current_user)]
app.include_router(health.router, prefix="/api")
app.include_router(users.router, prefix="/api", dependencies=logged_in)
app.include_router(agents.router, prefix="/api", dependencies=logged_in)
app.include_router(gpu_lock.router, prefix="/api", dependencies=logged_in)
app.include_router(gpu_stats.router, prefix="/api", dependencies=logged_in)
app.include_router(memories.router, prefix="/api", dependencies=logged_in)
app.include_router(conversations.router, prefix="/api", dependencies=logged_in)
app.include_router(attachments.router, prefix="/api", dependencies=logged_in)
app.include_router(chat.router, prefix="/api", dependencies=logged_in)

app.include_router(admin.router, prefix="/api", dependencies=[Depends(admin_user)])

# None when tracing is off (no OTEL_EXPORTER_OTLP_ENDPOINT).
tracer_provider = setup_tracing(app)
