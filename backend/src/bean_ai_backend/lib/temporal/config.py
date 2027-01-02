from pydantic_settings import BaseSettings, SettingsConfigDict


class TemporalSettings(BaseSettings):
    """TEMPORAL_ADDRESS, TEMPORAL_NAMESPACE and TEMPORAL_TASK_QUEUE, from the environment or
    backend/.env."""

    model_config = SettingsConfigDict(
        env_prefix="TEMPORAL_", env_file=".env", extra="ignore"
    )

    # host:port of Temporal's frontend, e.g. temporal-frontend.temporal.svc.cluster.local:7233.
    # Unset: there are no background jobs.
    address: str = ""
    # Has to exist already; the worker doesn't create it.
    namespace: str = "bean"
    task_queue: str = "bean"
