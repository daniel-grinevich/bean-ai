from pydantic import BaseModel


class Me(BaseModel):
    email: str
    # None until bean has matched this user to a Forgejo account.
    forgejo_username: str | None
