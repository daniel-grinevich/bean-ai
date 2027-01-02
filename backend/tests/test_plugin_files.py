"""The plugin folders: what stops the server, and what only makes a plugin unavailable."""

from pathlib import Path

import pytest

from bean_ai_backend.lib.plugins import PluginError, Plugins
from bean_ai_backend.lib.plugins.openapi import OpenApiSource

GOOD = """
name: coffee
description: Coffee machines
type: openapi
url: ${COFFEE_URL}/api
auth: shared
token: COFFEE_TOKEN
read_actions: [list_machines]
"""


@pytest.fixture(autouse=True)
def no_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COFFEE_URL", "")
    monkeypatch.setenv("COFFEE_TOKEN", "")


def write(folder: Path, manifest: str = GOOD, skill: str = "How to.") -> Path:
    plugin = folder / "coffee"
    plugin.mkdir()
    (plugin / "plugin.yaml").write_text(manifest)
    (plugin / "SKILL.md").write_text(skill)
    return folder


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("name: coffee", "name: tea", "have to match"),
        ("name: coffee", "", "name"),
        ("type: openapi", "type: magic", "type"),
        ("${COFFEE_URL}/api", "https://coffee.example.com", "never the address"),
        ("${COFFEE_URL}/api", "https://${COFFEE_URL}", "never the address"),
        ("${COFFEE_URL}/api", "${COFFEE_URL}.evil.com", "never the address"),
        ("${COFFEE_URL}/api", "${COFFEE_URL}@evil.com", "never the address"),
        ("token: COFFEE_TOKEN", "", "token"),
        ("token: COFFEE_TOKEN", "token: abc-123", "token"),
        ("auth: shared", "auth: none", "token"),
        ("read_actions: [list_machines]", "", "read_actions"),
        ("auth: shared", "auth: shared\nheaders: {a: b}", "headers"),
        ("name: coffee", "name: [", "isn't YAML"),
    ],
)
def test_a_broken_plugin_stops_the_server(
    tmp_path: Path, old: str, new: str, problem: str
) -> None:
    folder = write(tmp_path, GOOD.replace(old, new))
    with pytest.raises(PluginError, match="Plugin coffee") as caught:
        Plugins.from_env(folder)
    assert problem in str(caught.value)


def test_a_plugin_needs_a_skill(tmp_path: Path) -> None:
    folder = write(tmp_path, skill=" \n")
    with pytest.raises(PluginError, match=r"SKILL\.md is empty"):
        Plugins.from_env(folder)
    (folder / "coffee" / "SKILL.md").unlink()
    with pytest.raises(PluginError, match=r"SKILL\.md"):
        Plugins.from_env(folder)


def test_an_image_without_the_folder_does_not_start(tmp_path: Path) -> None:
    with pytest.raises(PluginError, match="no plugins folder"):
        Plugins.from_env(tmp_path / "plugins")


@pytest.mark.parametrize(
    ("url", "token", "reason"),
    [
        ("", "", "COFFEE_URL and COFFEE_TOKEN not set"),
        ("https://coffee.test", "", "COFFEE_TOKEN not set"),
        ("coffee.test", "t", "COFFEE_URL isn't a web address"),
        ("file:///etc/passwd", "t", "COFFEE_URL isn't a web address"),
        ("https://user:pw@coffee.test", "t", "COFFEE_URL isn't a web address"),
        ("https://coffee.test:port", "t", "COFFEE_URL isn't a web address"),
    ],
)
def test_bad_settings_only_make_it_unavailable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    url: str,
    token: str,
    reason: str,
) -> None:
    monkeypatch.setenv("COFFEE_URL", url)
    monkeypatch.setenv("COFFEE_TOKEN", token)
    plugin = Plugins.from_env(write(tmp_path)).get("coffee")
    assert plugin is not None and isinstance(plugin.source, str)
    assert reason in plugin.source
    assert reason in caplog.text


def test_with_its_settings_it_is_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COFFEE_URL", "https://coffee.test/")
    monkeypatch.setenv("COFFEE_TOKEN", "t")
    plugin = Plugins.from_env(write(tmp_path)).get("coffee")
    assert plugin is not None and isinstance(plugin.source, OpenApiSource)


def test_the_real_plugins_are_valid() -> None:
    forgejo = Plugins.from_env().get("forgejo")
    assert forgejo is not None
    assert forgejo.manifest.auth == "shared"
    # Every action the skill names can run.
    table = [
        line
        for line in forgejo.skill.splitlines()
        if line.startswith("| ") and "`" in line
    ]
    actions = {
        word
        for line in table
        for word in line.split("|")[2].replace("`", " ").replace(",", " ").split()
        if word not in ("then", "Action")
    }
    assert actions and actions <= forgejo.manifest.read_actions


def test_the_image_includes_the_plugins() -> None:
    assert "COPY plugins ./plugins" in Path("Dockerfile").read_text()
