from typing import Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class OidcSettings(BaseSettings):
    """OIDC_ISSUER and OIDC_AUDIENCE, from the environment or backend/.env."""

    model_config = SettingsConfigDict(
        env_prefix="OIDC_", env_file=".env", extra="ignore"
    )

    # Exactly as in the token's `iss`, e.g. https://auth.example.com.
    issuer: str = ""
    # The client id of the app oauth2-proxy logs in with.
    audience: str = ""

    @model_validator(mode="after")
    def both_or_neither(self) -> Self:
        # Fails closed: with half the settings the server doesn't start, rather than run unchecked.
        if bool(self.issuer) != bool(self.audience):
            raise ValueError("Set both OIDC_ISSUER and OIDC_AUDIENCE, or neither")
        return self
