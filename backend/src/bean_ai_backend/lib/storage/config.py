from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class StorageSettings(BaseSettings):
    """The STORAGE_* variables, from the environment or backend/.env."""

    model_config = SettingsConfigDict(
        env_prefix="STORAGE_", env_file=".env", extra="ignore"
    )

    # The S3 server, e.g. http://localhost:9000 for MinIO. Unset: bean runs without storage.
    url: str = ""
    access_key_id: str = Field(default="", repr=False)
    secret_access_key: str = Field(default="", repr=False)
    bucket: str = ""
    # MinIO doesn't care, but S3 requests are signed with one.
    region: str = "us-east-1"
