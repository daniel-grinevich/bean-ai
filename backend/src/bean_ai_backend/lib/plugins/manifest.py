"""plugin.yaml: where a service is, how to log in, and which actions only read."""

import re
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_URL = re.compile(r"\$\{([A-Z][A-Z0-9_]*)\}((?:/[\w.~-]+)*)/?")


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    # Also the folder's name, and the name of the connection that is granted to people.
    name: str = Field(pattern=r"^[a-z][a-z0-9-]*$")
    # One short line: everyone who has the plugin gets it in every prompt.
    description: str = Field(min_length=1, max_length=120, pattern=r"^[^\n]+$")
    type: Literal["openapi"]
    # ${SETTING} with an optional path. The repo is public, so never a hostname.
    url: str
    # shared: one login that bean keeps for everyone. per_user: each person's own.
    auth: Literal["none", "shared", "per_user"]
    # The setting that holds the shared login, and the word before it in the Authorization header.
    token: str | None = Field(default=None, pattern=r"^[A-Z][A-Z0-9_]*$")
    token_type: Literal["Bearer", "token"] = "Bearer"
    # Where the service has its OpenAPI or Swagger 2 list, after `url`.
    api_list: str = Field(default="/openapi.json", pattern=r"^/[\w./~-]+$")
    # The only actions bean runs. Checked by a person: what the service says about them doesn't count.
    read_actions: frozenset[str]

    @field_validator("url")
    @classmethod
    def _names_a_setting(cls, url: str) -> str:
        if not _URL.fullmatch(url):
            raise ValueError(
                "must be a setting and an optional path, like ${FORGEJO_URL}/api, "
                "never the address itself"
            )
        return url

    @model_validator(mode="after")
    def _token_matches_auth(self) -> Self:
        if (self.auth == "shared") != (self.token is not None):
            raise ValueError(
                "`token` names a setting when auth is shared, and only then"
            )
        return self

    @property
    def label(self) -> str:
        """The name as people write it: Navi Coffee."""
        return self.name.replace("-", " ").title()

    @property
    def url_parts(self) -> tuple[str, str]:
        """The setting's name, and the path after it."""
        match = _URL.fullmatch(self.url)
        assert match is not None  # _names_a_setting checked it
        return match[1], match[2]

    @property
    def settings(self) -> list[str]:
        """Every setting this plugin needs."""
        return [self.url_parts[0], *([self.token] if self.token else [])]
