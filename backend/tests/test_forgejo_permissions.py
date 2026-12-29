import pytest
from forgejo_fake import PERMS_TOKEN, FakeForgejo

from bean_ai_backend.lib.forgejo.permissions import (
    AccessDenied,
    UnknownForgejoUser,
    UserAccess,
    find_username,
)

pytestmark = pytest.mark.anyio

READ = {"repo.code": "read"}
WRITE = {"repo.code": "write", "repo.pulls": "write"}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def platform(fake: FakeForgejo) -> None:
    """The apps org's teams, as rainbow-road's bootstrap makes them (docs/app-platform.md 5.1)."""
    unit_read = {"repo.code": "read", "repo.pulls": "read"}
    fake.teams(
        fake.team(1, "Owners", "owner", {"repo.code": "owner"}, ["boss"]),
        fake.team(
            2,
            "maintainers",
            "read",
            {"repo.code": "write", "repo.pulls": "write"},
            ["dana"],
        ),
        fake.team(
            3, "readers", "read", {"repo.code": "read", "repo.pulls": "none"}, ["rita"]
        ),
        fake.team(
            4,
            "pullers",
            "read",
            {"repo.code": "none", "repo.packages": "read"},
            ["pat"],
        ),
        fake.team(
            5,
            "coffee-only",
            "read",
            unit_read,
            ["cora"],
            includes_all=False,
            repos=["coffee"],
        ),
        fake.team(6, "odd", "read", {"repo.code": "superuser"}, ["olga"]),
    )


async def access(fake: FakeForgejo, username: str) -> UserAccess:
    return await UserAccess.load(fake.client(PERMS_TOKEN), "apps", username)


async def test_a_maintainer_may_write() -> None:
    fake = FakeForgejo()
    platform(fake)

    await (await access(fake, "dana")).require("coffee", WRITE)


async def test_a_reader_may_read_but_not_write() -> None:
    fake = FakeForgejo()
    platform(fake)
    rita = await access(fake, "rita")

    await rita.require("coffee", READ)
    with pytest.raises(AccessDenied) as caught:
        await rita.require("coffee", WRITE)

    assert "repo.code: write (you have read)" in str(caught.value)
    assert "repo.pulls: write (you have none)" in str(caught.value)


async def test_an_owner_may_do_anything() -> None:
    fake = FakeForgejo()
    platform(fake)

    await (await access(fake, "boss")).require(
        "coffee", {**WRITE, "repo.wiki": "admin"}
    )


async def test_a_team_without_all_repos_counts_only_on_its_own() -> None:
    fake = FakeForgejo()
    platform(fake)
    cora = await access(fake, "cora")

    assert await cora.allows("coffee", READ)
    assert not await cora.allows("menu", READ)


async def test_strangers_packages_only_and_unknown_levels_get_nothing() -> None:
    fake = FakeForgejo()
    platform(fake)

    for username in ("stranger", "pat", "olga"):
        assert not await (await access(fake, username)).allows("coffee", READ), username


async def test_membership_is_asked_with_bean_perms_token() -> None:
    fake = FakeForgejo()
    platform(fake)

    await access(fake, "dana")

    assert {r.headers["Authorization"] for r in fake.requests} == {
        f"token {PERMS_TOKEN}"
    }
    assert fake.sent("GET", "/teams/2/members/dana")


def members(fake: FakeForgejo, *pairs: tuple[str, str]) -> None:
    fake.on(
        "GET",
        "/orgs/apps/members",
        [{"login": login, "email": email} for login, email in pairs],
    )


async def test_finds_the_one_member_with_the_email_ignoring_case() -> None:
    fake = FakeForgejo()
    members(fake, ("dana", "Dana@Example.com"), ("rita", "rita@example.com"))

    assert (
        await find_username(fake.client(PERMS_TOKEN), "apps", "dana@example.COM")
        == "dana"
    )


async def test_no_match_or_two_matches_is_refused() -> None:
    fake = FakeForgejo()
    # A hidden email comes back as Forgejo's placeholder, so it never matches.
    members(fake, ("dana", "dana@noreply.git.tailf9a785.ts.net"))
    with pytest.raises(UnknownForgejoUser, match="hide email address"):
        await find_username(fake.client(PERMS_TOKEN), "apps", "dana@example.com")

    fake = FakeForgejo()
    members(fake, ("dana", "dana@example.com"), ("dana2", "DANA@example.com"))
    with pytest.raises(UnknownForgejoUser, match=r"\(dana, dana2\)"):
        await find_username(fake.client(PERMS_TOKEN), "apps", "dana@example.com")
