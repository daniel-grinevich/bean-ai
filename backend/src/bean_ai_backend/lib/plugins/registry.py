"""The plugins in backend/plugins/, one folder each: plugin.yaml and SKILL.md.

A broken plugin stops the server from starting (fails closed). One whose settings are missing is
only unavailable: it says why, and the others work.
"""

import logging
from collections.abc import Iterable
from contextlib import AbstractAsyncContextManager, AsyncExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Self
from urllib.parse import urlsplit

import yaml
from pydantic import ValidationError

from .base import Source
from .config import read_settings
from .constants import PLUGINS_DIR
from .manifest import Manifest
from .openapi import OpenApiSource

logger = logging.getLogger(__name__)


class PluginError(RuntimeError):
    """A plugin's folder is wrong. Stops the server."""


@dataclass(frozen=True)
class Plugin:
    manifest: Manifest
    skill: str
    # Or why there is none, for the log and the person.
    source: Source | str


class Plugins:
    def __init__(self, plugins: Iterable[Plugin] = ()) -> None:
        self._by_name = {p.manifest.name: p for p in plugins}
        self._open = AsyncExitStack()

    @classmethod
    def from_env(cls, folder: Path = PLUGINS_DIR) -> Self:
        if not folder.is_dir():
            raise PluginError(f"There is no plugins folder at {folder.resolve()}")
        return cls(
            _load(path)
            for path in sorted(folder.iterdir())
            if path.is_dir() and not path.name.startswith((".", "_"))
        )

    def manifests(self) -> list[Manifest]:
        return [p.manifest for p in self._by_name.values()]

    def get(self, name: str) -> Plugin | None:
        return self._by_name.get(name)

    async def __aenter__(self) -> Self:
        for plugin in self._by_name.values():
            if isinstance(plugin.source, AbstractAsyncContextManager):
                await self._open.enter_async_context(plugin.source)
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._open.aclose()


def _load(folder: Path) -> Plugin:
    try:
        raw = yaml.safe_load((folder / "plugin.yaml").read_text())
        skill = (folder / "SKILL.md").read_text().strip()
    except OSError as e:
        raise PluginError(f"Plugin {folder.name}: can't read {e.filename}") from e
    except yaml.YAMLError as e:
        raise PluginError(f"Plugin {folder.name}: plugin.yaml isn't YAML: {e}") from e
    try:
        manifest = Manifest.model_validate(raw)
    except ValidationError as e:
        raise PluginError(f"Plugin {folder.name}: plugin.yaml is wrong:\n{e}") from e
    if manifest.name != folder.name:
        raise PluginError(
            f"Plugin {folder.name}: plugin.yaml calls it {manifest.name}; they have to match"
        )
    if not skill:
        raise PluginError(f"Plugin {folder.name}: SKILL.md is empty")
    source = _connect(manifest)
    if isinstance(source, str):
        logger.warning("plugin %s is unavailable: %s", manifest.name, source)
    return Plugin(manifest, skill, source)


def _connect(manifest: Manifest) -> Source | str:
    values = read_settings(manifest.settings)
    if missing := [name for name, value in values.items() if not value]:
        return f"{' and '.join(missing)} not set"
    setting, path = manifest.url_parts
    base = values[setting]
    try:
        parts = urlsplit(base)
        valid = parts.scheme in ("http", "https") and bool(parts.hostname)
        # Reading it checks that it's a number.
        _ = parts.port
    except ValueError:
        valid = False
    else:
        valid = valid and not (parts.username or parts.query or parts.fragment)
    if not valid:
        return f"{setting} isn't a web address like https://host"
    return OpenApiSource(
        base.rstrip("/") + path,
        manifest.api_list,
        token=values[manifest.token] if manifest.token else None,
        token_type=manifest.token_type,
    )
