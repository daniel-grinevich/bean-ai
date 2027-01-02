from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from ..agents.llms import KeyProvider, load_registry
from ..agents.registry import load_agents


# Reads values from environment variables or backend/.env (ANTHROPIC_API_KEY=..., OPEN_ROUTER_KEY=...).
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # bean's Postgres, e.g. postgresql://bean:bean@localhost:5432/bean. The server refuses to start
    # without it (main.lifespan); only tools that need no database (prompt_sync) run with it unset.
    database_url: str = Field(default="", repr=False)
    anthropic_api_key: str = Field(default="", repr=False)
    open_router_key: str = Field(default="", repr=False)
    # The model list (see models.yaml). Relative paths resolve from the working directory, like .env.
    models_file: Path = Path("models.yaml")
    # Optional override of the default model in models.yaml; must be one of its enabled ids.
    agent_model: str | None = None
    # Optional override of the default agent in agents.yaml; must be one of its ids.
    default_agent: str | None = None
    cors_origins: list[str] = ["http://localhost:5173"]
    # OTLP/HTTP collector for traces, e.g. Phoenix at http://localhost:6006 (/v1/traces is
    # appended). Unset: the server runs normally and sends no traces.
    otel_exporter_otlp_endpoint: str = ""
    # Phoenix's base URL, e.g. http://localhost:6006; where prompt_sync pushes the instructions.
    phoenix_url: str = ""
    # Sent as `Authorization: Bearer <key>`; needed when Phoenix has auth on.
    phoenix_api_key: str = Field(default="", repr=False)
    # Where this server runs; tags every trace and names the prompt version tag it runs.
    environment: Literal["local", "staging", "production"] = "local"
    # Where bean's users are, e.g. Europe/Lisbon: decides what "until Friday" means and when the
    # nightly jobs run.
    timezone: ZoneInfo = ZoneInfo("UTC")
    # Our vLLM server, without /v1, e.g. http://vllm.vllm.svc.cluster.local:8000. Unset: local
    # models show as unavailable.
    vllm_url: str = ""

    # Zitadel ids (`sub`) that are always admins, as JSON: ["123"]. Applied on their next request, and
    # the only way to get the first admin. Empty: nobody is made an admin.
    admin_zitadel_ids: list[str] = []

    def api_key(self, provider: KeyProvider) -> str:
        return {
            "anthropic": self.anthropic_api_key,
            "openrouter": self.open_router_key,
        }[provider]


settings = Settings()
# Loaded at import so a bad models or agents file stops the server at startup instead of on the first chat.
model_registry = load_registry(settings.models_file, settings.agent_model)
agents = load_agents(settings.default_agent)
