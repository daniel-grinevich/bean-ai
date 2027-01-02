"""A pretend Zitadel: signs tokens and serves its keys, and can go down or change its keys."""

import time
from typing import Any

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from bean_ai_backend.lib.oidc import IdTokenChecker

ISSUER = "https://login.test"
AUDIENCE = "bean-client"
KEYS_URL = f"{ISSUER}/oauth/v2/keys"


class FakeIssuer:
    def __init__(self) -> None:
        self.private: dict[str, rsa.RSAPrivateKey] = {}
        self.published: list[str] = []
        self.down = False
        self.fetches = 0
        self.now = 1000.0
        self.issuer_in_discovery = ISSUER
        self.new_key("key-1")

    def new_key(self, key_id: str, *, publish: bool = True) -> None:
        self.private[key_id] = rsa.generate_private_key(65537, 2048)
        if publish:
            self.published.append(key_id)

    def _jwk(self, key_id: str) -> dict[str, Any]:
        public = self.private[key_id].public_key()
        jwk = jwt.algorithms.RSAAlgorithm.to_jwk(public, as_dict=True)
        return {**jwk, "kid": key_id, "alg": "RS256", "use": "sig"}

    def _answer(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("down")
        if str(request.url) == KEYS_URL:
            self.fetches += 1
            return httpx.Response(
                200, json={"keys": list(map(self._jwk, self.published))}
            )
        assert str(request.url) == f"{ISSUER}/.well-known/openid-configuration"
        return httpx.Response(
            200, json={"issuer": self.issuer_in_discovery, "jwks_uri": KEYS_URL}
        )

    def checker(self) -> IdTokenChecker:
        return IdTokenChecker(
            ISSUER,
            AUDIENCE,
            transport=httpx.MockTransport(self._answer),
            clock=lambda: self.now,
        )

    def claims(self, **changes: Any) -> dict[str, Any]:
        """Alice's. A claim changed to None is left out."""
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            # Zitadel lists every app of the project, and the project.
            "aud": ["another-app", AUDIENCE, "project"],
            "azp": AUDIENCE,
            "sub": "alice-sub",
            "email": "alice@example.com",
            "email_verified": True,
            "iat": now,
            "exp": now + 12 * 3600,
        }
        return {k: v for k, v in {**claims, **changes}.items() if v is not None}

    def token(self, key_id: str = "key-1", **changes: Any) -> str:
        return jwt.encode(
            self.claims(**changes),
            self.private[key_id],
            algorithm="RS256",
            headers={"kid": key_id},
        )
