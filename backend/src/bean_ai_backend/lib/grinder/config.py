from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class GrinderSettings(BaseSettings):
    """GRINDER_URL and GRINDER_API_KEY, from the environment or backend/.env."""

    model_config = SettingsConfigDict(
        env_prefix="GRINDER_", env_file=".env", extra="ignore"
    )

    # e.g. http://grinder.cafe-gateway-production.svc.cluster.local:8000.
    url: str = ""
    api_key: str = Field(default="", repr=False)
