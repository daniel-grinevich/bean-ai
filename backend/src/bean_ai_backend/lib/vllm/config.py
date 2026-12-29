from pydantic_settings import BaseSettings, SettingsConfigDict


class VllmSettings(BaseSettings):
    """VLLM_URL, from the environment or backend/.env."""

    model_config = SettingsConfigDict(
        env_prefix="VLLM_", env_file=".env", extra="ignore"
    )

    # The server on servero7, without /v1, e.g. http://vllm.vllm.svc.cluster.local:8000.
    url: str = ""
