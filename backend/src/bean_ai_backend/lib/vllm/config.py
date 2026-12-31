from pydantic_settings import BaseSettings, SettingsConfigDict


class VllmSettings(BaseSettings):
    """VLLM_URL and VLLM_CONTROL_URL, from the environment or backend/.env."""

    model_config = SettingsConfigDict(
        env_prefix="VLLM_", env_file=".env", extra="ignore"
    )

    # The server on servero7, without /v1, e.g. http://vllm.vllm.svc.cluster.local:8000.
    url: str = ""
    # The switcher next to it, which changes the model, e.g. http://vllm.vllm.svc.cluster.local:8001.
    # Unset: bean can chat with whatever model runs, but not change it.
    control_url: str = ""
