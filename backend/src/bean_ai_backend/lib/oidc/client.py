import asyncio
import logging
import time
from collections.abc import Callable
from typing import Self

import httpx
import jwt
from pydantic import BaseModel, ValidationError

from .config import OidcSettings
from .constants import (
    ALGORITHMS,
    DISCOVERY_PATH,
    KEYS_MAX_AGE,
    KEYS_MIN_INTERVAL,
    LEEWAY,
    TIMEOUT_SECONDS,
)

logger = logging.getLogger(__name__)


class BadToken(Exception):
    """The token isn't a valid login for bean. The message never has the token in it."""


class KeysUnavailable(Exception):
    """The issuer's keys can't be fetched and none are cached, so no token can be checked."""


class _Discovery(BaseModel):
    issuer: str
    jwks_uri: str


class IdToken(BaseModel):
    """The claims bean uses, from a token that passed every check."""

    sub: str
    # Zitadel only puts it in with "User Info inside ID Token" on.
    email: str | None = None
    email_verified: bool | None = None
    # The app the token was made for.
    azp: str | None = None


class IdTokenChecker:
    def __init__(
        self,
        issuer: str,
        audience: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._issuer = issuer
        self._audience = audience
        self._http = httpx.AsyncClient(timeout=TIMEOUT_SECONDS, transport=transport)
        self._clock = clock
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at: float | None = None
        self._tried_at: float | None = None
        self._fetching = asyncio.Lock()

    @classmethod
    def from_env(cls) -> Self | None:
        """None if the settings aren't set; then bean trusts oauth2-proxy's headers alone."""
        settings = OidcSettings()
        if not settings.issuer:
            logger.warning(
                "OIDC_ISSUER and OIDC_AUDIENCE aren't set: login tokens aren't checked, and "
                "anyone who can reach this server directly can say who they are"
            )
            return None
        return cls(settings.issuer, settings.audience)

    async def check(self, token: str) -> IdToken:
        """Raises BadToken or KeysUnavailable. Both mean: not logged in."""
        try:
            key_id = jwt.get_unverified_header(token).get("kid")
        except jwt.PyJWTError as e:
            raise BadToken("not a token") from e
        if not isinstance(key_id, str):
            raise BadToken("no key id")
        key = await self._key(key_id)
        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=ALGORITHMS,
                audience=self._audience,
                issuer=self._issuer,
                leeway=LEEWAY,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
            checked = IdToken.model_validate(claims)
        except (jwt.PyJWTError, ValidationError) as e:
            # The type only: a validation error's text has the claims in it.
            raise BadToken(type(e).__name__) from e
        # Zitadel puts every app of the project in `aud`, so `aud` alone would let a login for a
        # neighbouring app in. Without `azp`, bean has to be the only one in `aud`.
        if checked.azp is None and claims["aud"] not in (
            self._audience,
            [self._audience],
        ):
            raise BadToken("made for several apps, without saying which")
        if checked.azp is not None and checked.azp != self._audience:
            raise BadToken("made for another app")
        return checked

    async def _key(self, key_id: str) -> jwt.PyJWK:
        if self._stale() or key_id not in self._keys:
            async with self._fetching:
                # Someone else may have fetched them while this waited.
                if (self._stale() or key_id not in self._keys) and self._may_fetch():
                    await self._fetch()
        if not self._keys:
            raise KeysUnavailable
        if key_id not in self._keys:
            raise BadToken("unknown key id")
        return self._keys[key_id]

    def _stale(self) -> bool:
        return (
            self._fetched_at is None
            or self._clock() - self._fetched_at > KEYS_MAX_AGE.total_seconds()
        )

    def _may_fetch(self) -> bool:
        return (
            self._tried_at is None
            or self._clock() - self._tried_at >= KEYS_MIN_INTERVAL.total_seconds()
        )

    async def _fetch(self) -> None:
        """Replaces the keys. If that fails the old ones stay in use (open, for keys that were good
        before), so a short outage at the issuer doesn't log everyone out."""
        self._tried_at = self._clock()
        try:
            found = _Discovery.model_validate_json(
                await self._get(self._issuer.rstrip("/") + DISCOVERY_PATH)
            )
            if found.issuer != self._issuer:
                raise ValueError("the issuer calls itself something else")
            keys = jwt.PyJWKSet.from_json((await self._get(found.jwks_uri)).decode())
        except (httpx.HTTPError, ValueError, jwt.PyJWTError) as e:
            logger.error(
                "fetching the login keys failed (%d cached): %r", len(self._keys), e
            )
            return
        self._keys = {key.key_id: key for key in keys.keys if key.key_id}
        self._fetched_at = self._clock()

    async def _get(self, url: str) -> bytes:
        res = await self._http.get(url)
        res.raise_for_status()
        return res.content

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()
