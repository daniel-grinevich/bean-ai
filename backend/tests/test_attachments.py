import asyncio
import json
import re
from collections.abc import Iterator
from typing import BinaryIO
from uuid import uuid4

import psycopg
import pytest
from conftest import BOB
from fastapi.testclient import TestClient
from pydantic_ai.messages import (
    BinaryContent,
    ModelMessage,
    RetryPromptPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from test_api import LOCAL, events

from bean_ai_backend.agents.factory import get_agent
from bean_ai_backend.core.config import agents, model_registry, settings
from bean_ai_backend.core.connections import Connections
from bean_ai_backend.core.database import make_sessions, open_engine
from bean_ai_backend.lib.storage import StorageClient, StorageError
from bean_ai_backend.services.artifacts import constants
from bean_ai_backend.services.artifacts.cleanup import delete_unused
from bean_ai_backend.services.artifacts.files import clean_filename
from bean_ai_backend.services.artifacts.text import read_lines, search_lines

PNG = b"\x89PNG\r\n\x1a\n" + b"pixels"


class FakeStorage(StorageClient):
    """A bucket in memory. `down` makes every call fail."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.down = False

    def _check(self) -> None:
        if self.down:
            raise StorageError("down")

    async def upload(self, key: str, file: BinaryIO) -> None:
        self._check()
        self.files[key] = file.read()

    async def download(self, key: str) -> bytes:
        self._check()
        return self.files[key]

    async def delete(self, key: str) -> None:
        self._check()
        self.files.pop(key, None)


@pytest.fixture
def storage(client: TestClient) -> FakeStorage:
    fake = FakeStorage()
    client.app.state.connections = Connections(forgejo=None, vllm=None, storage=fake)
    return fake


@pytest.fixture
def seen(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[list[ModelMessage]]]:
    """What the model was sent, one entry per turn. It always answers "ok"."""
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    calls: list[list[ModelMessage]] = []

    async def answer(messages: list[ModelMessage], info: AgentInfo):
        calls.append(messages)
        yield "ok"

    agent = get_agent(agents.default, model_registry.default)
    with agent.override(model=FunctionModel(stream_function=answer)):
        yield calls


def upload(client: TestClient, name: str, data: bytes, **kwargs):
    return client.post("/api/attachments", files={"file": (name, data)}, **kwargs)


def ask(client: TestClient, message: str = "look", **body):
    return client.post("/api/chat", json={"message": message, **body})


def prompts(messages: list[ModelMessage]) -> list:
    return [
        p.content for m in messages for p in m.parts if isinstance(p, UserPromptPart)
    ]


def count(database_url: str, table: str) -> int:
    with psycopg.connect(database_url) as c:
        return c.execute(f"select count(*) from {table}").fetchone()[0]


def test_upload_then_read_back(client: TestClient, storage: FakeStorage) -> None:
    res = upload(client, "../photo.png", PNG)
    assert res.status_code == 201
    body = res.json()
    assert body == {
        "id": body["id"],
        "filename": "photo.png",
        "content_type": "image/png",
        "size": len(PNG),
    }
    res = client.get(f"/api/attachments/{body['id']}")
    assert res.content == PNG
    assert res.headers["content-type"] == "image/png"
    assert res.headers["x-content-type-options"] == "nosniff"


def test_html_is_served_as_plain_text(client: TestClient, storage: FakeStorage) -> None:
    id = upload(client, "a.html", b"<script>alert(1)</script>").json()["id"]
    res = client.get(f"/api/attachments/{id}")
    assert res.headers["content-type"].startswith("text/plain")


@pytest.mark.parametrize(
    ("data", "status"),
    [
        (b"", 415),
        (b"PK\x03\x04\xff\xfe", 415),
        (b"a\0b", 415),
        (b"%PDF-1.4 broken", 415),
        (b"x" * (constants.MAX_FILE_BYTES + 1), 413),
        (PNG + b"x" * constants.MAX_IMAGE_BYTES, 413),
        (b"%PDF-" + b"x" * constants.MAX_FILE_BYTES, 413),
    ],
)
def test_refused_files_store_nothing(
    client: TestClient,
    storage: FakeStorage,
    database_url: str,
    data: bytes,
    status: int,
) -> None:
    res = upload(client, "file", data)
    assert res.status_code == status
    assert res.json()["detail"]
    assert storage.files == {}
    assert count(database_url, "artifacts") == 0


def test_filenames_are_one_clean_line() -> None:
    assert clean_filename('C:\\docs\\a\n"b>.txt') == "ab.txt"
    assert clean_filename(None) == clean_filename("\n") == "file"


def test_without_storage_uploads_are_refused(client: TestClient) -> None:
    assert upload(client, "a.txt", b"hi").status_code == 503


def test_storage_down_is_an_error_and_leaves_no_row(
    client: TestClient, storage: FakeStorage, database_url: str
) -> None:
    storage.down = True
    assert upload(client, "a.txt", b"hi").status_code == 503
    assert count(database_url, "artifacts") == 0


def test_a_failed_save_deletes_the_stored_file(
    client: TestClient, storage: FakeStorage, database_url: str
) -> None:
    with psycopg.connect(database_url) as c:
        c.execute("alter table user_artifacts add constraint no check (false)")
    with pytest.raises(Exception, match="no"):
        upload(client, "a.txt", b"hi")
    assert storage.files == {}
    assert count(database_url, "artifacts") == 0


def test_another_users_file_does_not_exist(
    client: TestClient,
    storage: FakeStorage,
    seen: list,
    database_url: str,
) -> None:
    id = upload(client, "secret.txt", b"secret", headers=BOB).json()["id"]
    assert client.get(f"/api/attachments/{id}").status_code == 404
    assert client.get(f"/api/attachments/{uuid4()}").status_code == 404
    assert ask(client, attachment_ids=[id]).status_code == 404
    # The refused message leaves no empty chat behind.
    assert count(database_url, "conversations") == 0
    assert seen == []


def test_text_goes_into_the_prompt(
    client: TestClient, storage: FakeStorage, seen: list
) -> None:
    id = upload(client, "a.py", b"print('hi')").json()["id"]
    assert events(ask(client, attachment_ids=[id]).text)[-1] == ("done", {})
    assert prompts(seen[0]) == [["look", "<file name=\"a.py\">\nprint('hi')\n</file>"]]


def test_an_image_stays_out_of_postgres_but_in_later_turns(
    client: TestClient, storage: FakeStorage, seen: list, database_url: str
) -> None:
    file = upload(client, "a.png", PNG).json()
    first = events(ask(client, attachment_ids=[file["id"]]).text)
    conversation = first[0][1]["conversation_id"]
    [[text, label, image]] = prompts(seen[0])
    assert (text, label) == ("look", "Attached file: a.png")
    assert isinstance(image, BinaryContent) and image.data == PNG

    with psycopg.connect(database_url) as c:
        saved = c.execute("select model_history::text from conversations").fetchone()[0]
    assert f"[[file {file['id']}]]" in saved
    assert "binary" not in saved

    ask(client, "and now?", conversation_id=conversation)
    again = prompts(seen[1])
    assert again[0][2].data == PNG
    assert again[1] == "and now?"

    shown = client.get(f"/api/conversations/{conversation}").json()["messages"]
    assert [m["attachments"] for m in shown] == [[file], [], [], []]


def test_typing_a_marker_opens_nothing(
    client: TestClient, storage: FakeStorage, seen: list
) -> None:
    theirs = upload(client, "a.png", PNG, headers=BOB).json()["id"]
    mine = upload(client, "b.txt", b"b").json()["id"]
    marker = f"[[file {theirs}]]"
    first = events(ask(client, marker, attachment_ids=[mine]).text)
    ask(client, "next", conversation_id=first[0][1]["conversation_id"])
    assert prompts(seen[1])[0][0] == marker


def test_a_file_that_cannot_be_read_stops_the_turn(
    client: TestClient, storage: FakeStorage, seen: list, database_url: str
) -> None:
    id = upload(client, "a.txt", b"hi").json()["id"]
    storage.down = True
    name, data = events(ask(client, attachment_ids=[id]).text)[-1]
    assert name == "error" and "attached files" in data["message"]
    assert seen == []
    assert count(database_url, "messages") == 0


def test_local_models_refuse_images(
    client: TestClient, storage: FakeStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def loaded(*args: object) -> str:
        return LOCAL

    monkeypatch.setattr("bean_ai_backend.routers.chat.get_or_lock_model", loaded)
    id = upload(client, "a.png", PNG).json()["id"]
    res = ask(client, model=LOCAL, attachment_ids=[id])
    assert res.status_code == 422
    assert "a.png" in res.json()["detail"]


def test_cleanup_deletes_only_old_unused_files(
    client: TestClient, storage: FakeStorage, seen: list, database_url: str
) -> None:
    def clean() -> tuple[int, int]:
        async def go() -> tuple[int, int]:
            async with open_engine(database_url) as engine:
                return await delete_unused(make_sessions(engine), storage)

        return asyncio.run(go())

    used = upload(client, "used.txt", b"used").json()["id"]
    first = events(ask(client, attachment_ids=[used]).text)
    upload(client, "old.txt", b"old")
    with psycopg.connect(database_url) as c:
        c.execute("update artifacts set created_at = now() - interval '2 days'")
        c.execute(
            "insert into artifacts (kind, storage_key, filename, content_type, size, created_at)"
            " values ('agent_record', 'r', 'r', 'text/plain', 1, now() - interval '2 days')"
        )
    upload(client, "new.txt", b"new")

    storage.down = True
    assert clean() == (0, 1)
    assert count(database_url, "artifacts") == 4
    storage.down = False
    assert clean() == (1, 0)
    assert sorted(storage.files.values()) == [b"new", b"used"]

    # Deleting the chat frees its files.
    client.delete(f"/api/conversations/{first[0][1]['conversation_id']}")
    assert clean() == (1, 0)
    assert list(storage.files.values()) == [b"new"]


def test_half_set_up_storage_stops_the_start(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STORAGE_URL", "http://minio.test")
    for name in ("ACCESS_KEY_ID", "SECRET_ACCESS_KEY", "BUCKET"):
        monkeypatch.setenv(f"STORAGE_{name}", "")
    with pytest.raises(RuntimeError, match="STORAGE_BUCKET"):
        StorageClient.from_env()


def pdf(*pages: str) -> bytes:
    """A PDF with one line of text per page, written by hand."""
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objects = [
        "<</Type/Catalog/Pages 2 0 R>>",
        f"<</Type/Pages/Kids[{kids}]/Count {len(pages)}>>",
        "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    for i, text in enumerate(pages):
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
        objects += [
            f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents {5 + 2 * i} 0 R"
            + "/Resources<</Font<</F1 3 0 R>>>>>>",
            f"<</Length {len(stream)}>>stream\n{stream}\nendstream",
        ]
    out, offsets = b"%PDF-1.4\n", []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{n} 0 obj{body}endobj\n".encode()
    table = "".join(f"{o:010} 00000 n \n" for o in offsets)
    size = len(objects) + 1
    return (
        out
        + (
            f"xref\n0 {size}\n0000000000 65535 f \n{table}"
            f"trailer<</Size {size}/Root 1 0 R>>\nstartxref\n{len(out)}\n%%EOF"
        ).encode()
    )


def test_files_never_cost_more_than_their_budget(
    client: TestClient, storage: FakeStorage, seen: list
) -> None:
    small = b"s" * (constants.INLINE_CHARS - 10)
    ids = [
        upload(client, name, data).json()["id"]
        for name, data in [
            ("small.txt", small),
            ("late.txt", b"x" * 100),  # small, but the budget is used up
            ("long.txt", b"line\n" * 1_000_000),
        ]
    ]
    ask(client, attachment_ids=ids)
    [[_, first, second, third]] = prompts(seen[0])
    assert small.decode() in first
    assert f'id="{ids[1]}"' in second and "read_attachment" in second
    assert f'id="{ids[2]}" lines="1000000"' in third
    assert len(second) + len(third) < 2_000


def test_short_pdfs_are_sent_whole_and_long_ones_as_text(
    client: TestClient, storage: FakeStorage, seen: list
) -> None:
    short, long = pdf("Page one"), pdf(*[f"Clause {n}" for n in range(1, 12)])
    ids = [upload(client, "a.pdf", d).json()["id"] for d in (short, long)]
    ask(client, attachment_ids=ids)
    [[_, _, whole, text]] = prompts(seen[0])
    assert isinstance(whole, BinaryContent) and whole.data == short
    assert "[page 11]\nClause 11" in text


def test_reading_in_pieces_covers_the_file_once() -> None:
    text = "\n".join(f"row {n}" for n in range(3000)) + "\n" + "z" * 5000
    start, rows = 1, []
    while start:
        *lines, footer = read_lines(text, start).split("\n")
        assert sum(map(len, lines)) + len(lines) <= constants.READ_CHARS
        rows += [line.split(": ", 1)[1] for line in lines]
        more = re.search(r"start_line=(\d+)", footer)
        start = int(more[1]) if more else 0
    assert "\n".join(rows[:3000]) == text[: text.index("\nz")]
    assert "".join(rows[3000:]) == "z" * 5000
    assert read_lines(text, 9999) == "The file has lines 1 to 3005."


def test_search_shows_the_match_and_a_limited_number() -> None:
    text = "a" * 900 + "Needle\n" + "needle\n" * 100
    result = search_lines(text, "NEEDLE").split("\n")
    assert result[0].startswith("1: ") and "Needle" in result[0]
    assert result[-1] == f"(The first {constants.SEARCH_HITS} of 101 matches.)"
    assert "Nothing" in search_lines(text, "hay")


@pytest.mark.parametrize("theirs", [False, True])
def test_the_agent_reads_a_long_file_only_if_it_is_the_users(
    client: TestClient,
    storage: FakeStorage,
    monkeypatch: pytest.MonkeyPatch,
    theirs: bool,
) -> None:
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    headers = BOB if theirs else {}
    id = upload(client, "a.txt", b"the code is 1234\n", headers=headers).json()["id"]
    answers: list[str] = []

    async def model(messages: list[ModelMessage], info: AgentInfo):
        answers.extend(
            str(p.content)
            for p in messages[-1].parts
            if isinstance(p, ToolReturnPart | RetryPromptPart)
        )
        if answers:
            yield "ok"
        else:
            yield {
                0: DeltaToolCall(
                    name="search_attachment",
                    json_args=json.dumps({"file_id": id, "query": "CODE"}),
                )
            }

    agent = get_agent(agents.default, model_registry.default)
    with agent.override(model=FunctionModel(stream_function=model)):
        ask(client)
    [answer] = answers
    assert answer.startswith("There is no file") if theirs else "1234" in answer
