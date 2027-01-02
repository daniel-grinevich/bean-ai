"""How bean logs. Every module does `logger = logging.getLogger(__name__)`; this decides what a line
looks like: JSON on a server, where Alloy sends it to Loki, and plain text on a laptop.

Never log what people write: no messages, replies, memories or file contents. log_errors.py keeps
them out of the errors that libraries raise.
"""

import json
import logging
import logging.config
import sys
import time
from contextvars import ContextVar
from datetime import UTC, datetime
from types import TracebackType
from uuid import uuid4

from opentelemetry import trace
from starlette.datastructures import MutableHeaders
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .constants import QUIET_PATHS, REQUEST_ID_HEADER
from .log_errors import error_message, format_error, scrub

logger = logging.getLogger(__name__)

# What every line of the current request carries, like request_id and user_id.
_context: ContextVar[dict[str, str] | None] = ContextVar("log_context", default=None)


def add_log_context(**values: object) -> None:
    """Put these on every line logged from here on in this request."""
    added = {name: str(value) for name, value in values.items()}
    _context.set((_context.get() or {}) | added)


def _trace_id() -> str | None:
    """The same id as in Phoenix. None when this isn't traced."""
    span = trace.get_current_span().get_span_context()
    return trace.format_trace_id(span.trace_id) if span.is_valid else None


def _message(record: logging.LogRecord) -> str:
    if not isinstance(record.args, tuple) or not record.args:
        return scrub(record.getMessage())
    args = (
        error_message(a) if isinstance(a, BaseException) else a for a in record.args
    )
    return scrub(str(record.msg) % tuple(args))


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, object] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": _message(record),
            **(_context.get() or {}),
        }
        if trace_id := _trace_id():
            line["trace_id"] = trace_id
        if record.exc_info and record.exc_info[1]:
            line["traceback"] = format_error(record.exc_info[1])
        return json.dumps(line, ensure_ascii=False)


class TextFormatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__(
            "%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S"
        )


def _log_crash(
    kind: type[BaseException], exc: BaseException, tb: TracebackType | None
) -> None:
    if issubclass(kind, KeyboardInterrupt):
        sys.__excepthook__(kind, exc, tb)
        return
    logger.critical("the process crashed", exc_info=(kind, exc, tb))


def setup_logging(environment: str) -> None:
    """Call once, when a process starts. Also takes over uvicorn's own logging."""
    if environment != "local":
        # Python would print it itself, as many lines and with the values left in.
        sys.excepthook = _log_crash
    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "lines": {
                    "()": TextFormatter if environment == "local" else JsonFormatter
                }
            },
            "handlers": {
                "console": {"class": "logging.StreamHandler", "formatter": "lines"}
            },
            "root": {"level": "INFO", "handlers": ["console"]},
            "loggers": {
                "uvicorn": {"handlers": [], "propagate": True},
                "uvicorn.error": {"handlers": [], "propagate": True},
                # RequestLogs replaces it.
                "uvicorn.access": {"handlers": [], "propagate": False},
                # A line for every call to a model or to Prometheus.
                "httpx": {"level": "WARNING"},
                "httpx2": {"level": "WARNING"},
            },
        }
    )


class RequestLogs:
    """Gives each request an id, sends it back in a header, and logs how the request ended.

    The context isn't reset afterwards: each request is its own task, and uvicorn logs a crash after
    this returns, which should still carry the ids.
    """

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        request_id = uuid4().hex
        _context.set({"request_id": request_id})
        if trace_id := _trace_id():
            add_log_context(trace_id=trace_id)
        started = time.monotonic()
        status: int | None = None
        crashed = False

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        try:
            await self._app(scope, receive, send_with_id)
        except Exception:
            crashed = True
            if status is None:
                # Starlette would answer this outside of here, so without the header.
                answer = PlainTextResponse("Internal Server Error", status_code=500)
                await answer(scope, receive, send_with_id)
            raise
        finally:
            # Without the query string: it can hold what someone typed.
            method, path = scope["method"], scope["path"]
            if crashed or status is None or status >= 500:
                level = logging.ERROR
            elif status < 400 and path in QUIET_PATHS:
                level = logging.DEBUG
            else:
                level = logging.INFO
            ms = round((time.monotonic() - started) * 1000)
            end = "crashed" if crashed else "ended"
            logger.log(level, "%s %s %s, %s in %s ms", method, path, status, end, ms)
