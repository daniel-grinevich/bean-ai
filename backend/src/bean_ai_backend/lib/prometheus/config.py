from pydantic_settings import BaseSettings, SettingsConfigDict


class PrometheusSettings(BaseSettings):
    """PROMETHEUS_URL, from the environment or backend/.env."""

    model_config = SettingsConfigDict(
        env_prefix="PROMETHEUS_", env_file=".env", extra="ignore"
    )

    # e.g. http://prometheus.monitoring.svc.cluster.local:9090.
    url: str = ""
