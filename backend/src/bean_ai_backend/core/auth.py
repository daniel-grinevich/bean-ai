"""Who is asking, from what oauth2-proxy sends (rainbow-road docs/sso.md).

Two checks:
- The network: only bean-frontend may reach bean-backend, and only oauth2-proxy may reach
  bean-frontend (NetworkPolicies in rainbow-road base/bean/networkpolicy.yaml).
- The login token, when OIDC_ISSUER and OIDC_AUDIENCE are set: Zitadel's signed ID token in
  `Authorization: Bearer` has to say the same as the headers, so a made-up header is refused.

Locally there is no proxy; the Vite dev server adds the headers from VITE_DEV_USER_SUB /
VITE_DEV_USER_EMAIL (frontend/vite.config.ts). The backend has no dev mode of its own.

Fails closed: a request without both headers, or without a good token when tokens are checked, gets
401 on every route that needs a user, which is every route except /api/health (main.py).
"""

import logging
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from ..lib.oidc import BadToken, IdTokenChecker, KeysUnavailable
from ..models.user import User
from ..services.access.admins import make_admin_from_settings
from ..services.users import upsert_from_identity
from .config import settings
from .connections import ConnectionsDep
from .database import SessionsDep
from .logs import add_log_context

logger = logging.getLogger(__name__)

USER_HEADER = "X-Forwarded-User"
EMAIL_HEADER = "X-Forwarded-Email"
# Longer values are refused rather than stored: a Zitadel sub is ~18 digits, an email ≤ 254 chars.
MAX_HEADER_LENGTH = 320


@dataclass(frozen=True)
class ProxyIdentity:
    # Zitadel's `sub`.
    sub: str
    email: str


def read_proxy_identity(request: Request) -> ProxyIdentity | None:
    """The identity in the request's headers, or None if either is missing, empty or too long."""
    sub = request.headers.get(USER_HEADER, "").strip()
    email = request.headers.get(EMAIL_HEADER, "").strip()
    if not sub or not email or max(len(sub), len(email)) > MAX_HEADER_LENGTH:
        return None
    return ProxyIdentity(sub=sub, email=email)


async def check_token(
    request: Request, identity: ProxyIdentity, checker: IdTokenChecker
) -> None:
    """Raises BadToken unless the login token is good and is this person's, or KeysUnavailable."""
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise BadToken("no token")
    claims = await checker.check(token.strip())
    if claims.sub != identity.sub:
        raise BadToken(f"the token is for someone other than {USER_HEADER}")
    # The email decides whose Forgejo permissions someone gets (agents/tools/apps.py), so it has to
    # be in the token too.
    if claims.email is None:
        raise BadToken(
            'no email in the token: turn on "User Info inside ID Token" in Zitadel'
        )
    if claims.email_verified is False:
        raise BadToken("the email isn't verified")
    if claims.email.casefold() != identity.email.casefold():
        raise BadToken(f"the token has another email than {EMAIL_HEADER}")


async def current_user(
    request: Request, sessions: SessionsDep, connections: ConnectionsDep
) -> User:
    """The logged-in user (created on their first request). 401 if it isn't certain who it is."""
    identity = read_proxy_identity(request)
    if identity is None:
        logger.warning(
            "401 for %s %s: no usable %s / %s headers",
            request.method,
            request.url.path,
            USER_HEADER,
            EMAIL_HEADER,
        )
        raise HTTPException(status_code=401, detail="Not logged in")
    if connections.oidc is not None:
        try:
            await check_token(request, identity, connections.oidc)
        except BadToken as e:
            logger.warning(
                "401 for %s %s: login token refused: %s",
                request.method,
                request.url.path,
                e,
            )
            raise HTTPException(status_code=401, detail="Not logged in") from None
        except KeysUnavailable:
            logger.error(
                "401 for %s %s: no keys to check the login token with",
                request.method,
                request.url.path,
            )
            raise HTTPException(status_code=401, detail="Not logged in") from None
    async with sessions.begin() as session:
        user = await upsert_from_identity(session, identity.sub, identity.email)
        if not user.is_admin and user.zitadel_sub in settings.admin_zitadel_ids:
            await make_admin_from_settings(session, user)
    add_log_context(user_id=user.id)
    return user


CurrentUserDep = Annotated[User, Depends(current_user)]


async def admin_user(user: CurrentUserDep) -> User:
    """403 for everyone who isn't an admin right now: is_admin was just read from the database."""
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Only admins can do this")
    return user


AdminDep = Annotated[User, Depends(admin_user)]
