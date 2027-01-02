import base64
import hmac
import json
import logging
import time
from dataclasses import replace

import jwt
import pytest
from conftest import ALICE, BOB
from cryptography.hazmat.primitives import serialization
from fastapi.testclient import TestClient
from oidc_fake import AUDIENCE, ISSUER, FakeIssuer
from pydantic import ValidationError

from bean_ai_backend.lib.oidc import BadToken, IdTokenChecker, KeysUnavailable

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def issuer() -> FakeIssuer:
    return FakeIssuer()


@pytest.fixture
def checked(client: TestClient, issuer: FakeIssuer) -> TestClient:
    """The app with the token check on. Alice's headers, no token."""
    state = client.app.state  # type: ignore[attr-defined]
    state.connections = replace(state.connections, oidc=issuer.checker())
    return client


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# Through the app


def test_a_good_token_logs_you_in(checked: TestClient, issuer: FakeIssuer) -> None:
    res = checked.get("/api/me", headers=bearer(issuer.token()))
    assert res.status_code == 200
    assert res.json()["email"] == "alice@example.com"


@pytest.mark.parametrize(
    "authorization",
    [None, "", "Bearer", "Bearer  ", "Bearer nonsense", "Basic YWxpY2U6eA=="],
)
def test_headers_without_a_token_are_refused(
    checked: TestClient, authorization: str | None
) -> None:
    headers = {} if authorization is None else {"Authorization": authorization}
    assert checked.get("/api/me", headers=headers).status_code == 401


def test_a_made_up_header_is_refused_with_someone_elses_token(
    checked: TestClient, issuer: FakeIssuer
) -> None:
    alices = bearer(issuer.token())
    assert checked.get("/api/me", headers={**BOB, **alices}).status_code == 401
    # Her own id with Bob's email would give her his Forgejo permissions.
    his_email = {**ALICE, "X-Forwarded-Email": "bob@example.com"}
    assert checked.get("/api/me", headers={**his_email, **alices}).status_code == 401


@pytest.mark.parametrize("claims", [{"email": None}, {"email_verified": False}])
def test_the_email_has_to_be_in_the_token_and_verified(
    checked: TestClient, issuer: FakeIssuer, claims: dict
) -> None:
    token = issuer.token(**claims)
    assert checked.get("/api/me", headers=bearer(token)).status_code == 401


def test_refused_when_the_keys_cant_be_fetched(
    checked: TestClient, issuer: FakeIssuer
) -> None:
    issuer.down = True
    assert checked.get("/api/me", headers=bearer(issuer.token())).status_code == 401


def test_the_token_is_never_logged(
    checked: TestClient, issuer: FakeIssuer, caplog: pytest.LogCaptureFixture
) -> None:
    token = issuer.token(exp=int(time.time()) - 3600)
    with caplog.at_level(logging.DEBUG, logger="bean_ai_backend"):
        assert checked.get("/api/me", headers=bearer(token)).status_code == 401
    assert "ExpiredSignatureError" in caplog.text
    assert token not in caplog.text
    assert "alice" not in caplog.text


def test_health_needs_no_token(checked: TestClient) -> None:
    assert checked.get("/api/health").status_code == 200


# The checks one by one


def hs256(claims: dict, secret: bytes) -> str:
    """By hand: PyJWT refuses to sign with a public key."""

    def part(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    header = {"alg": "HS256", "typ": "JWT", "kid": "key-1"}
    body = ".".join(part(json.dumps(x).encode()) for x in (header, claims))
    return f"{body}.{part(hmac.digest(secret, body.encode(), 'sha256'))}"


@pytest.mark.parametrize(
    "claims",
    [
        {"iss": "https://evil.test"},
        {"aud": ["another-app"]},
        {"azp": "another-app"},
        {"azp": None, "aud": ["bean-client", "another-app"]},
        {"exp": int(time.time()) - 3600},
        {"exp": None},
        {"sub": None},
        {"aud": None},
    ],
    ids=lambda c: "-".join(map(str, c)),
)
async def test_bad_claims(issuer: FakeIssuer, claims: dict) -> None:
    with pytest.raises(BadToken):
        await issuer.checker().check(issuer.token(**claims))


async def test_bad_signatures(issuer: FakeIssuer) -> None:
    checker = issuer.checker()
    claims, kid = issuer.claims(), {"kid": "key-1"}
    impostor = FakeIssuer()
    public = (
        issuer.private["key-1"]
        .public_key()
        .public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    forged = [
        impostor.token(),
        jwt.encode(claims, None, algorithm="none", headers=kid),
        # The public key as an HMAC secret.
        hs256(claims, public),
        jwt.encode(claims, issuer.private["key-1"], algorithm="RS256"),  # no key id
    ]
    for token in forged:
        with pytest.raises(BadToken):
            await checker.check(token)


async def test_keys_are_cached_and_a_new_key_is_picked_up(issuer: FakeIssuer) -> None:
    checker = issuer.checker()
    for _ in range(3):
        await checker.check(issuer.token())
    assert issuer.fetches == 1
    issuer.new_key("key-2")
    issuer.now += 31
    assert (await checker.check(issuer.token("key-2"))).sub == "alice-sub"
    assert issuer.fetches == 2


async def test_unknown_key_ids_cant_cause_many_fetches(issuer: FakeIssuer) -> None:
    checker = issuer.checker()
    await checker.check(issuer.token())
    issuer.new_key("secret", publish=False)
    issuer.now += 31
    for _ in range(5):
        with pytest.raises(BadToken):
            await checker.check(issuer.token("secret"))
    assert issuer.fetches == 2


async def test_cached_keys_survive_an_outage_but_not_a_withdrawal(
    issuer: FakeIssuer,
) -> None:
    checker = issuer.checker()
    await checker.check(issuer.token())
    issuer.down = True
    issuer.now += 3601
    await checker.check(issuer.token())
    issuer.down = False
    issuer.new_key("key-2")
    issuer.published.remove("key-1")
    issuer.now += 31
    with pytest.raises(BadToken):
        await checker.check(issuer.token("key-1"))


async def test_no_keys_is_refused_then_tried_again_later(issuer: FakeIssuer) -> None:
    checker = issuer.checker()
    issuer.down = True
    with pytest.raises(KeysUnavailable):
        await checker.check(issuer.token())
    issuer.down = False
    with pytest.raises(KeysUnavailable):
        await checker.check(issuer.token())
    issuer.now += 31
    await checker.check(issuer.token())


async def test_keys_from_an_issuer_with_another_name_are_not_used(
    issuer: FakeIssuer,
) -> None:
    issuer.issuer_in_discovery = "https://evil.test"
    with pytest.raises(KeysUnavailable):
        await issuer.checker().check(issuer.token())


# Settings


def test_unset_settings_warn_once_and_check_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    assert IdTokenChecker.from_env() is None
    assert caplog.text.count("login tokens aren't checked") == 1


def test_half_the_settings_stop_the_start(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OIDC_ISSUER", ISSUER)
    with pytest.raises(ValidationError, match="Set both"):
        IdTokenChecker.from_env()
    monkeypatch.setenv("OIDC_AUDIENCE", AUDIENCE)
    assert IdTokenChecker.from_env() is not None
