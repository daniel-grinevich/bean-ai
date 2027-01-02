import asyncio
from collections.abc import Callable
from uuid import uuid4

import pytest
from conftest import ALICE, BOB
from fastapi.testclient import TestClient
from test_identity import chat

from bean_ai_backend.core.config import settings
from bean_ai_backend.core.database import make_sessions, open_engine
from bean_ai_backend.main import app
from bean_ai_backend.services.access import access, admins, manage
from bean_ai_backend.services.access.connections import (
    NewConnection,
    ensure_connections,
)
from bean_ai_backend.services.access.errors import NotAllowed

FORGEJO = NewConnection("forgejo", "Git", "tools", "openapi", "per_user")
GPUS = NewConnection("gpus", "Local models", "model", "vllm", "none")


def in_database[T](url: str, work: Callable) -> T:
    """Runs work(sessions) the way the server would, in its own engine."""

    async def run():
        async with open_engine(url) as engine:
            return await work(make_sessions(engine))

    return asyncio.run(run())


@pytest.fixture
def admin(
    client: TestClient, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> TestClient:
    """Alice, an admin, with Bob and two connections in the database."""
    monkeypatch.setattr(settings, "admin_zitadel_ids", ["alice-sub"])
    assert client.get("/api/me").json()["is_admin"] is True
    client.get("/api/me", headers=BOB)
    add_connections(database_url, FORGEJO, GPUS)
    return client


def add_connections(url: str, *wanted: NewConnection) -> list[str]:
    async def work(sessions):
        async with sessions.begin() as session:
            return await ensure_connections(session, wanted)

    return in_database(url, work)


def allowed(url: str, user_id: str) -> dict[str, str]:
    async def work(sessions):
        async with sessions.begin() as session:
            return await access.work_out(session, user_id)

    return in_database(url, work)


def ids(client: TestClient, what: str, key: str) -> dict[str, str]:
    return {x[key]: x["id"] for x in client.get(f"/api/admin/{what}").json()}


def person_id(client: TestClient, email: str) -> str:
    return ids(client, "people", "email")[email]


def ok(res) -> None:
    assert res.status_code in (201, 204), res.text


# Who gets in


def admin_routes() -> list[tuple[str, str]]:
    paths = app.openapi()["paths"]
    return [
        (method.upper(), path)
        for path, methods in paths.items()
        if path.startswith("/api/admin")
        for method in methods
    ]


@pytest.mark.parametrize(("method", "path"), admin_routes())
def test_every_admin_route_is_403_for_others(
    admin: TestClient, method: str, path: str
) -> None:
    some_id = str(uuid4())
    for name in ("user_id", "group_id", "connection_id"):
        path = path.replace(f"{{{name}}}", some_id)
    res = admin.request(method, path, headers=BOB, json={"level": "use", "name": "x"})
    assert res.status_code == 403
    assert res.json() == {"detail": "Only admins can do this"}
    admin.headers.clear()
    assert admin.request(method, path).status_code == 401


def test_there_are_admin_routes_to_test() -> None:
    assert len(admin_routes()) == 15


def test_nobody_is_an_admin_without_the_setting(client: TestClient) -> None:
    assert client.get("/api/me").json()["is_admin"] is False
    assert client.get("/api/admin/people").status_code == 403


# What people have


def test_an_admin_has_no_connections_by_being_one(
    admin: TestClient, database_url: str
) -> None:
    assert allowed(database_url, person_id(admin, "alice@example.com")) == {}


def test_grants_add_up_and_the_highest_level_wins(
    admin: TestClient, database_url: str
) -> None:
    bob = person_id(admin, "bob@example.com")
    alice = person_id(admin, "alice@example.com")
    conn = ids(admin, "connections", "name")
    everyone = ids(admin, "groups", "name")["everyone"]
    navi = admin.post("/api/admin/groups", json={"name": " Navi "}).json()
    assert navi["name"] == "navi"

    url = "/api/admin"
    ok(
        admin.put(
            f"{url}/groups/{everyone}/grants/{conn['gpus']}", json={"level": "use"}
        )
    )
    ok(
        admin.put(
            f"{url}/groups/{navi['id']}/grants/{conn['gpus']}",
            json={"level": "control"},
        )
    )
    ok(admin.put(f"{url}/people/{bob}/grants/{conn['forgejo']}", json={"level": "use"}))
    assert allowed(database_url, bob) == {"gpus": "use", "forgejo": "use"}
    assert allowed(database_url, alice) == {"gpus": "use"}

    ok(admin.put(f"{url}/groups/{navi['id']}/members/{bob}"))
    assert allowed(database_url, bob) == {"gpus": "control", "forgejo": "use"}
    reasons = admin.get(f"{url}/people/{bob}").json()["reasons"]
    assert [
        (r["connection"], r["source"], r["group"], r["level"]) for r in reasons
    ] == [
        ("forgejo", "direct", None, "use"),
        ("gpus", "everyone", "everyone", "use"),
        ("gpus", "group", "navi", "control"),
    ]

    # A direct `use` doesn't lower what the group gives.
    ok(admin.put(f"{url}/people/{bob}/grants/{conn['gpus']}", json={"level": "use"}))
    assert allowed(database_url, bob)["gpus"] == "control"

    ok(admin.delete(f"{url}/groups/{navi['id']}"))
    assert allowed(database_url, bob) == {"gpus": "use", "forgejo": "use"}


def test_someone_not_in_the_database_gets_nothing(
    admin: TestClient, database_url: str
) -> None:
    gpus = ids(admin, "connections", "name")["gpus"]
    everyone = ids(admin, "groups", "name")["everyone"]
    ok(admin.put(f"/api/admin/groups/{everyone}/grants/{gpus}", json={"level": "use"}))
    assert allowed(database_url, str(uuid4())) == {}


def test_taking_a_grant_away_works_on_the_next_message(
    admin: TestClient, fake_model: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[dict[str, str]] = []
    real = access.work_out

    async def watched(session, user_id):
        seen.append(await real(session, user_id))
        return seen[-1]

    monkeypatch.setattr(access, "work_out", watched)
    bob = person_id(admin, "bob@example.com")
    forgejo = ids(admin, "connections", "name")["forgejo"]
    grant = f"/api/admin/people/{bob}/grants/{forgejo}"

    ok(admin.put(grant, json={"level": "control"}))
    conversation = chat(admin, "hi", headers=BOB)[0][1]["conversation_id"]
    ok(admin.delete(grant))
    res = admin.post(
        "/api/chat",
        json={"message": "again", "conversation_id": conversation},
        headers=BOB,
    )
    assert res.status_code == 200
    assert seen == [{"forgejo": "control"}, {}]


# Connections


def test_connections_are_added_once_and_granted_to_nobody(
    admin: TestClient, database_url: str
) -> None:
    changed = NewConnection("forgejo", "other text", "model", "mcp", "shared")
    extra = NewConnection("weather", "", "tools", "openapi", "none")
    assert add_connections(database_url, changed, extra) == ["weather"]
    assert add_connections(database_url) == []
    found = {c["name"]: c for c in admin.get("/api/admin/connections").json()}
    assert found["forgejo"]["description"] != "other text"
    for email in ("alice@example.com", "bob@example.com"):
        assert allowed(database_url, person_id(admin, email)) == {}


# Groups


def test_everyone_cant_be_changed_or_copied(admin: TestClient) -> None:
    everyone = ids(admin, "groups", "name")["everyone"]
    bob = person_id(admin, "bob@example.com")
    url = f"/api/admin/groups/{everyone}"
    assert admin.delete(url).status_code == 409
    assert admin.put(f"{url}/members/{bob}").status_code == 409
    assert admin.delete(f"{url}/members/{bob}").status_code == 409
    for name in ("everyone", "Everyone "):
        res = admin.post("/api/admin/groups", json={"name": name})
        assert res.status_code == 409
    for name in ("", " ", "-x", "a" * 51, "a\nb"):
        res = admin.post("/api/admin/groups", json={"name": name})
        assert res.status_code == 422, name


def test_things_that_dont_exist_are_404(admin: TestClient) -> None:
    nope = uuid4()
    bob = person_id(admin, "bob@example.com")
    forgejo = ids(admin, "connections", "name")["forgejo"]
    url, use = "/api/admin", {"level": "use"}
    assert admin.get(f"{url}/people/{nope}").status_code == 404
    assert admin.put(f"{url}/people/{nope}/admin").status_code == 404
    for path in (
        f"people/{nope}/grants/{forgejo}",
        f"people/{bob}/grants/{nope}",
        f"groups/{nope}/grants/{forgejo}",
    ):
        assert admin.put(f"{url}/{path}", json=use).status_code == 404
        assert admin.delete(f"{url}/{path}").status_code == 404
    bad = admin.put(f"{url}/people/{bob}/grants/{forgejo}", json={"level": "owner"})
    assert bad.status_code == 422


# Admins


def test_the_last_admin_cant_remove_themselves(
    admin: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "admin_zitadel_ids", [])
    alice = person_id(admin, "alice@example.com")
    bob = person_id(admin, "bob@example.com")
    res = admin.delete(f"/api/admin/people/{alice}/admin")
    assert (res.status_code, res.json()["detail"]) == (
        409,
        "Bean needs at least one admin.",
    )
    # Removing someone who isn't an admin changes nothing either.
    ok(admin.delete(f"/api/admin/people/{bob}/admin"))

    ok(admin.put(f"/api/admin/people/{bob}/admin"))
    ok(admin.delete(f"/api/admin/people/{alice}/admin"))
    assert admin.get("/api/admin/people", headers=ALICE).status_code == 403
    assert admin.get("/api/admin/people", headers=BOB).status_code == 200


def test_an_admin_from_the_setting_cant_be_removed_here(admin: TestClient) -> None:
    ok(admin.put(f"/api/admin/people/{person_id(admin, 'bob@example.com')}/admin"))
    alice = person_id(admin, "alice@example.com")
    res = admin.delete(f"/api/admin/people/{alice}/admin", headers=BOB)
    assert res.status_code == 409
    assert "ADMIN_ZITADEL_IDS" in res.json()["detail"]


def test_two_admins_removing_each_other_leave_one(
    admin: TestClient, database_url: str
) -> None:
    alice = person_id(admin, "alice@example.com")
    bob = person_id(admin, "bob@example.com")
    ok(admin.put(f"/api/admin/people/{bob}/admin"))

    async def work(sessions):
        async def remove(by: str, target: str) -> None:
            async with sessions.begin() as session:
                await admins.remove_admin(
                    session,
                    await manage.get_person(session, by),
                    await manage.get_person(session, target),
                    [],
                )
                # Long enough for the other one to be waiting.
                await asyncio.sleep(0.2)

        return await asyncio.gather(
            remove(alice, bob), remove(bob, alice), return_exceptions=True
        )

    results = in_database(database_url, work)
    assert {type(r) for r in results} == {type(None), NotAllowed}


# The record


def test_every_change_is_recorded_once(admin: TestClient) -> None:
    bob = person_id(admin, "bob@example.com")
    forgejo = ids(admin, "connections", "name")["forgejo"]
    grant = f"/api/admin/people/{bob}/grants/{forgejo}"
    navi = admin.post("/api/admin/groups", json={"name": "navi"}).json()["id"]
    # Each twice: the second changes nothing, so it isn't recorded.
    for _ in range(2):
        ok(admin.put(grant, json={"level": "use"}))
    for _ in range(2):
        ok(admin.put(grant, json={"level": "control"}))
    for _ in range(2):
        ok(admin.delete(grant))
    for _ in range(2):
        ok(admin.put(f"/api/admin/groups/{navi}/members/{bob}"))
    ok(admin.delete(f"/api/admin/groups/{navi}"))

    found = admin.get("/api/admin/changes").json()
    assert {c["changed_by"] for c in found} == {"alice@example.com"}
    assert [(c["action"], c["target"], c["detail"]) for c in reversed(found)] == [
        ("make_admin", "alice@example.com", "ADMIN_ZITADEL_IDS"),
        ("create_group", "navi", ""),
        ("give", "bob@example.com", "forgejo: use"),
        ("give", "bob@example.com", "forgejo: control"),
        ("take_away", "bob@example.com", "forgejo: control"),
        ("add_member", "bob@example.com", "navi"),
        ("delete_group", "navi", ""),
    ]
