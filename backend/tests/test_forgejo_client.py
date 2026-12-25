import base64

import httpx
import pytest
from forgejo_fake import BOT_TOKEN, URL, FakeForgejo

from bean_ai_backend.lib.forgejo import (
    ForgejoClient,
    ForgejoError,
    ForgejoUnreachable,
    open_clients,
)
from bean_ai_backend.lib.forgejo.client import FileChange, TooLarge

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_sends_the_token_and_maps_404_to_none() -> None:
    fake = FakeForgejo()
    fake.repo("coffee", description="Brew timer")

    async with fake.client() as client:
        repo = await client.get_repo("apps", "coffee")
        missing = await client.get_repo("apps", "nope")

    assert repo is not None and repo.description == "Brew timer"
    assert missing is None
    assert fake.requests[0].headers["Authorization"] == f"token {BOT_TOKEN}"
    assert str(fake.requests[0].url) == f"{URL}/api/v1/repos/apps/coffee"


async def test_4xx_is_an_error_with_forgejos_message() -> None:
    fake = FakeForgejo()
    fake.on(
        "GET",
        "/repos/apps/coffee",
        {"message": "token does not have scope"},
        status=403,
    )

    async with fake.client() as client:
        with pytest.raises(ForgejoError) as caught:
            await client.get_repo("apps", "coffee")

    assert caught.value.status == 403
    assert caught.value.message == "token does not have scope"


async def test_5xx_and_connection_failures_are_unreachable() -> None:
    fake = FakeForgejo()
    fake.on("GET", "/repos/apps/coffee", {"message": "boom"}, status=502)
    async with fake.client() as client:
        with pytest.raises(ForgejoUnreachable, match="HTTP 502"):
            await client.get_repo("apps", "coffee")

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    async with ForgejoClient(URL, "t", transport=httpx.MockTransport(refuse)) as client:
        with pytest.raises(ForgejoUnreachable, match="ConnectError"):
            await client.get_repo("apps", "coffee")


async def test_tree_pages_by_total_count_not_truncated() -> None:
    fake = FakeForgejo()
    entries = [{"path": f"f{i}", "type": "blob", "size": i} for i in range(1500)]

    def tree(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        batch = entries[(page - 1) * 1000 : page * 1000]
        # Forgejo sets truncated on every page once the total is over one page.
        return httpx.Response(
            200, json={"tree": batch, "truncated": True, "total_count": 1500}
        )

    fake.on("GET", f"/repos/apps/coffee/git/trees/{'a' * 40}", handler=tree)

    async with fake.client() as client:
        got, total = await client.get_tree("apps", "coffee", "a" * 40, max_entries=5000)
        capped, _ = await client.get_tree("apps", "coffee", "a" * 40, max_entries=10)

    assert total == 1500
    assert [e.path for e in got] == [e["path"] for e in entries]
    assert len(capped) == 10


async def test_raw_reads_stop_at_max_bytes_and_archives_refuse_to() -> None:
    fake = FakeForgejo()
    fake.on("GET", "/repos/apps/coffee/raw/big.txt", content=b"x" * 5000)
    fake.on("GET", f"/repos/apps/coffee/archive/{'a' * 40}.tar.gz", content=b"y" * 5000)

    async with fake.client() as client:
        data = await client.read_raw("apps", "coffee", "big.txt", "main", 100)
        with pytest.raises(TooLarge):
            await client.get_archive("apps", "coffee", "a" * 40, 100)

    assert data == b"x" * 100


async def test_change_files_sends_one_commit_on_a_new_branch() -> None:
    fake = FakeForgejo()
    fake.on(
        "POST", "/repos/apps/coffee/contents", {"commit": {"sha": "c" * 40}}, status=201
    )

    async with fake.client() as client:
        sha = await client.change_files(
            "apps",
            "coffee",
            base="main",
            new_branch="bean/x",
            message="msg",
            files=[
                FileChange("create", "a.txt", content=b"hi"),
                FileChange("update", "b.txt", content=b"yo", sha="s1"),
                FileChange("delete", "c.txt", sha="s2"),
            ],
        )

    assert sha == "c" * 40
    assert fake.body("POST", "/repos/apps/coffee/contents") == {
        "branch": "main",
        "new_branch": "bean/x",
        "message": "msg",
        "files": [
            {
                "operation": "create",
                "path": "a.txt",
                "content": base64.b64encode(b"hi").decode(),
            },
            {
                "operation": "update",
                "path": "b.txt",
                "content": base64.b64encode(b"yo").decode(),
                "sha": "s1",
            },
            {"operation": "delete", "path": "c.txt", "sha": "s2"},
        ],
    }


async def test_branch_names_keep_their_slashes() -> None:
    fake = FakeForgejo()
    fake.on("GET", "/repos/apps/coffee/branches/bean/x", {"commit": {"id": "b" * 40}})

    async with fake.client() as client:
        assert await client.resolve_ref("apps", "coffee", "bean/x") == "b" * 40
        assert await client.resolve_ref("apps", "coffee", "c" * 40) == "c" * 40
        assert await client.resolve_ref("apps", "coffee", "nope") is None


async def test_open_clients_leaves_out_a_client_without_its_token() -> None:
    async with open_clients(URL, "bot", "") as (bot, perms):
        assert isinstance(bot, ForgejoClient)
        assert perms is None
    async with open_clients("", "bot", "perms") as (bot, perms):
        assert bot is None and perms is None
