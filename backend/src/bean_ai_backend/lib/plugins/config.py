from collections.abc import Iterable
from typing import Any

from pydantic import create_model
from pydantic_settings import BaseSettings, SettingsConfigDict


class _FromEnv(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


def read_settings(names: Iterable[str]) -> dict[str, str]:
    """These settings from the environment or backend/.env. An unset one is empty."""
    # Any: create_model's way of taking fields by name.
    fields: dict[str, Any] = {name: (str, "") for name in names}
    return create_model("PluginSettings", __base__=_FromEnv, **fields)().model_dump()
