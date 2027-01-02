from fastapi import APIRouter

from ..core.auth import CurrentUserDep
from ..schemas.users import Me

router = APIRouter()


# Who bean thinks is logged in: for the UI, and to check after a deploy that a forged
# X-Forwarded-User doesn't get through oauth2-proxy.
@router.get("/me")
async def me(user: CurrentUserDep) -> Me:
    return Me(
        email=user.email,
        forgejo_username=user.forgejo_username,
        is_admin=user.is_admin,
    )
