from pydantic import BaseModel


class Me(BaseModel):
    email: str
    # None until bean has matched this user to a Forgejo account.
    forgejo_username: str | None
    # Shows the admin page. The server checks again on every admin route.
    is_admin: bool
