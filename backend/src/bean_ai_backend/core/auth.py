"""Who is asking, from the headers oauth2-proxy sets (rainbow-road docs/sso.md).

The headers are trusted because of the network, not the request: in staging and production only
bean-frontend may reach bean-backend, and only oauth2-proxy may reach bean-frontend
(NetworkPolicies in rainbow-road base/bean/networkpolicy.yaml). Locally there is no proxy; the Vite
dev server adds the headers from VITE_DEV_USER_SUB / VITE_DEV_USER_EMAIL (frontend/vite.config.ts).
The backend has no dev mode of its own.

Fails closed: a request without both headers gets 401 on every route that needs a user, which is
every route except /api/health (main.py).
"""

import logging
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from ..models.user import User
from ..services.users import upsert_from_identity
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


async def current_user(request: Request, sessions: SessionsDep) -> User:
    """The logged-in user (created on their first request). 401 without identity headers."""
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
    async with sessions.begin() as session:
        user = await upsert_from_identity(session, identity.sub, identity.email)
    add_log_context(user_id=user.id)
    return user


CurrentUserDep = Annotated[User, Depends(current_user)]
