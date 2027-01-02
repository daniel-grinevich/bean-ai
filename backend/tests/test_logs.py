import asyncio
import json
import logging
import socket
import sys
import threading
import time
from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from pydantic import BaseModel, ValidationError
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from bean_ai_backend.agents.factory import get_agent
from bean_ai_backend.core.config import agents, model_registry, settings
from bean_ai_backend.core.constants import QUIET_PATHS, REQUEST_ID_HEADER
from bean_ai_backend.core.database import open_engine
from bean_ai_backend.core.log_errors import error_message, format_error
from bean_ai_backend.core.logs import JsonFormatter, RequestLogs, setup_logging
from bean_ai_backend.services.chat import conversations

SECRET = "my very private diary"


class Lines(logging.Handler):
    """Every line as it would be printed on a server."""

    def __init__(self) -> None:
        super().__init__()
        self.setFormatter(JsonFormatter())
        self.text = ""

    def emit(self, record: logging.LogRecord) -> None:
        # The test client's own lines.
        if not record.name.startswith("httpx"):
            self.text += self.format(record) + "\n"

    def all(self) -> list[dict[str, str]]:
        return [json.loads(line) for line in self.text.splitlines()]

    def one(self, start: str) -> dict[str, str]:
        [line] = [x for x in self.all() if x["message"].startswith(start)]
        return line


@pytest.fixture
def lines() -> Iterator[Lines]:
    handler = Lines()
    root = logging.getLogger()
    level = root.level
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    yield handler
    root.removeHandler(handler)
    root.setLevel(level)


@pytest.fixture
def chat_model(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The default model answers with a line logged halfway through."""
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")

    async def reply(messages: list[ModelMessage], info: AgentInfo):
        yield "hi "
        logging.getLogger("tool").info("halfway")
        yield SECRET

    agent = get_agent(agents.default, model_registry.default)
    with agent.override(model=FunctionModel(stream_function=reply)):
        yield


@pytest.fixture
def crashing_server() -> Iterator[str]:
    """A real uvicorn, because the test client doesn't log crashes."""
    app = FastAPI()
    app.add_middleware(RequestLogs)

    @app.get("/crash")
    async def crash() -> None:
        raise RuntimeError("boom")

    @app.get("/crash-halfway")
    async def crash_halfway() -> StreamingResponse:
        async def body() -> AsyncIterator[str]:
            yield "hi"
            raise RuntimeError("boom")

        return StreamingResponse(body())

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_config=None))
    thread = threading.Thread(target=server.run)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.01)
    assert server.started
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


def test_a_line_is_json_with_its_traceback(lines: Lines) -> None:
    try:
        raise ValueError("first")
    except ValueError as first:
        try:
            raise RuntimeError("second\nline") from first
        except RuntimeError:
            logging.getLogger("some.module").exception("it broke for %s", "x")

    [line] = lines.all()
    assert line["level"] == "error"
    assert line["logger"] == "some.module"
    assert line["message"] == "it broke for x"
    assert line["time"].endswith("+00:00")
    assert "trace_id" not in line
    tb = line["traceback"]
    assert tb.index("ValueError: first") < tb.index("RuntimeError: second\nline")
    assert "test_logs.py" in tb


def test_a_streamed_chat_has_the_same_ids_from_start_to_end(
    client: TestClient, lines: Lines, chat_model: None
) -> None:
    res = client.post("/api/chat", json={"message": SECRET})
    assert SECRET in res.text

    chat = lines.one("turn started")
    assert chat["request_id"] == res.headers[REQUEST_ID_HEADER]
    assert chat["conversation_id"] in res.text
    assert chat["user_id"]
    for start in ("halfway", "turn finished: ", "POST /api/chat 200, ended"):
        line = lines.one(start)
        for name in ("request_id", "conversation_id", "user_id"):
            assert line[name] == chat[name], (start, name)
    assert SECRET not in lines.text
    assert "alice@example.com" not in lines.text


def test_each_request_starts_clean(client: TestClient, lines: Lines) -> None:
    first = client.get("/api/me").headers[REQUEST_ID_HEADER]
    second = client.get("/api/nothing-here").headers[REQUEST_ID_HEADER]

    assert first != second
    assert "user_id" in lines.one("GET /api/me 200")
    assert "user_id" not in lines.one("GET /api/nothing-here 404")


@pytest.mark.parametrize(
    ("path", "end"),
    [
        ("/crash", "GET /crash 500, crashed"),
        ("/crash-halfway", "GET /crash-halfway 200, crashed"),
    ],
)
def test_a_crash_has_the_same_id_in_the_header_and_in_uvicorns_line(
    crashing_server: str, lines: Lines, path: str, end: str
) -> None:
    with httpx.stream("GET", crashing_server + path) as res:
        request_id = res.headers[REQUEST_ID_HEADER]
        try:
            res.read()
        except httpx.RemoteProtocolError:
            assert path == "/crash-halfway"
    # uvicorn logs after the client has its answer.
    deadline = time.monotonic() + 5
    while "Exception in ASGI" not in lines.text and time.monotonic() < deadline:
        time.sleep(0.01)

    uvicorn_line = lines.one("Exception in ASGI application")
    assert uvicorn_line["request_id"] == request_id
    assert "RuntimeError: boom" in uvicorn_line["traceback"]
    ended = lines.one(end)
    assert ended["request_id"] == request_id
    assert ended["level"] == "error"


def test_lines_have_the_trace_id_phoenix_shows(lines: Lines) -> None:
    with TracerProvider().get_tracer("test").start_as_current_span("chat") as span:
        logging.getLogger("x").info("traced")
    trace_id = lines.one("traced")["trace_id"]
    assert trace_id == format(span.get_span_context().trace_id, "032x")


@pytest.mark.parametrize("path", sorted(QUIET_PATHS))
def test_quiet_paths_are_only_logged_when_they_fail(lines: Lines, path: str) -> None:
    status = 200

    async def asgi(scope, receive, send) -> None:
        await send({"type": "http.response.start", "status": status, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    client = TestClient(RequestLogs(asgi))
    client.get(path)
    assert lines.all() == []

    status = 503
    client.get(path)
    assert lines.one(f"GET {path} 503")["level"] == "error"


# A null in a required column: Postgres answers with the whole row in DETAIL.
def test_a_failed_save_does_not_log_the_chat(
    client: TestClient,
    lines: Lines,
    chat_model: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def broken_save(session, user_id, conversation_id, message, *_) -> None:
        await session.execute(
            text("insert into conversations (user_id, title) values (null, :title)"),
            {"title": message},
        )

    monkeypatch.setattr(conversations, "record_turn", broken_save)
    res = client.post("/api/chat", json={"message": SECRET})
    assert "couldn't be saved" in res.text

    failed = lines.one("saving the turn failed")
    assert "NotNullViolation" in failed["traceback"]
    assert "column: user_id" in failed["traceback"]
    assert SECRET not in lines.text
    assert lines.one("turn finished with an error")["level"] == "warning"


async def _database_error(url: str, sql: str) -> Exception:
    async with open_engine(url) as engine, engine.connect() as conn:
        with pytest.raises(DBAPIError) as failed:
            await conn.execute(text(sql), {"value": SECRET})
    return failed.value


def test_a_value_postgres_cannot_read_is_not_logged(database_url: str) -> None:
    error = asyncio.run(_database_error(database_url, "select cast(:value as uuid)"))
    assert SECRET in str(error)
    logged = format_error(error)
    assert SECRET not in logged
    assert "sqlstate: 22P02" in logged


class Reply(BaseModel):
    score: int


def _validation_error() -> Exception:
    try:
        Reply.model_validate({"score": SECRET})
    except ValidationError as e:
        return e
    raise AssertionError


@pytest.mark.parametrize(
    ("error", "kept"),
    [
        (_validation_error(), "Reply: int_parsing at score"),
        (
            ModelHTTPError(400, "some-model", {"message": SECRET}),
            "status_code: 400, model_name: some-model",
        ),
    ],
)
def test_errors_that_quote_their_input_are_summed_up(
    error: Exception, kept: str
) -> None:
    assert SECRET in str(error)
    outer = RuntimeError("the run failed")
    outer.__cause__ = ExceptionGroup("several", [error])

    logged = format_error(outer)
    assert SECRET not in logged
    assert kept in logged
    assert "RuntimeError: the run failed" in logged


def test_an_error_put_in_the_message_is_summed_up_too(lines: Lines) -> None:
    error = ModelHTTPError(400, "some-model", {"message": SECRET})
    logging.getLogger("x").error("failed for %s: %s", "bob@example.com", error)

    message = lines.one("failed for")["message"]
    assert message == f"failed for <email>: {error_message(error)}"
    assert SECRET not in message


def test_a_crashed_script_logs_one_json_line(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    try:
        setup_logging("production")
        error = RuntimeError("boom")
        sys.excepthook(RuntimeError, error, None)
    finally:
        root.handlers[:] = handlers
        root.setLevel(level)

    line = json.loads(capsys.readouterr().err)
    assert line["level"] == "critical"
    assert "RuntimeError: boom" in line["traceback"]
