from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ForgejoSettings(BaseSettings):
    """FORGEJO_URL, FORGEJO_TOKEN and FORGEJO_PERMS_TOKEN, from the environment or backend/.env."""

    model_config = SettingsConfigDict(
        env_prefix="FORGEJO_", env_file=".env", extra="ignore"
    )

    # e.g. https://git.tailf9a785.ts.net
    url: str = ""
    # bean-bot's token (write:repository, write:issue, read:organization): reads, branches, PRs.
    token: str = Field(default="", repr=False)
    # bean-perms' token (an `apps` owner, read:organization only): permission checks only.
    perms_token: str = Field(default="", repr=False)

    def missing(self) -> list[str]:
        """The variables that still have to be set; Forgejo needs all of them."""
        return [
            f"FORGEJO_{name.upper()}"
            for name in type(self).model_fields
            if not getattr(self, name)
        ]
