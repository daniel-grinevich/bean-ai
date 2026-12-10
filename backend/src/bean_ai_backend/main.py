import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from psycopg import OperationalError

from . import health
from .agents import router as agents
from .chat import router as chat
from .conversations import router as conversations
from .core.config import settings
from .core.database import open_pool
from .core.observability import setup_tracing
from .db.migrate import migrate
from .users import router as me
from .users.dependencies import current_user

logger = logging.getLogger("bean")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    if not settings.database_url:
        raise RuntimeError(
            "DATABASE_URL is not set: bean keeps users and conversations in Postgres"
        )
    await migrate(settings.database_url)
    async with open_pool(settings.database_url) as pool:
        app.state.pool = pool
        yield


app = FastAPI(title="Bean AI", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(OperationalError)
async def database_unavailable(request: Request, exc: OperationalError) -> JSONResponse:
    logger.error(
        "database unavailable for %s %s: %s", request.method, request.url.path, exc
    )
    return JSONResponse(status_code=503, content={"detail": "Database unavailable"})


logged_in = [Depends(current_user)]
app.include_router(health.router, prefix="/api")
app.include_router(me.router, prefix="/api", dependencies=logged_in)
app.include_router(agents.router, prefix="/api", dependencies=logged_in)
app.include_router(conversations.router, prefix="/api", dependencies=logged_in)
app.include_router(chat.router, prefix="/api", dependencies=logged_in)

# None when tracing is off (no OTEL_EXPORTER_OTLP_ENDPOINT).
tracer_provider = setup_tracing(app)
