"""The app platform's catalog contract (rainbow-road docs/app-platform.md, sections 2.2 and 5.3).

A merged `apps/<name>.json` on `apps/catalog` asks the reconciler for the repo `apps/<name>`. The
reconciler (app-platform/platform/reconciler/reconcile.sh) is the real gate; bean checks the same
rules first so a bad request fails here, with a reason, instead of in the reconciler's log.
"""

import json
import re

APPS_ORG = "apps"
CATALOG_REPO = "catalog"
APP_DOMAIN = "tailf9a785.ts.net"

NAME_RE = re.compile(r"[a-z]([a-z0-9-]{0,28}[a-z0-9])?")
MAX_DESCRIPTION = 255

# The template repos in `apps`, with what each is for (docs/app-platform.md 2.7).
TEMPLATES = {
    "template-static": "static site served by Caddy, no database",
    "template-dynamic": "FastAPI (Python) + Postgres",
    "template-tanstack": "TanStack Start (React, TypeScript) on Bun + Postgres",
}

# Copy of app-platform/platform/reconciler/reserved-names.txt on rainbow-road main (2026-11-28).
# Keep it equal to that file; the reconciler refuses these names either way.
RESERVED_NAMES = frozenset(
    {
        "app-platform",
        "apps",
        "apps-archive",
        "apps-postgres",
        "argocd",
        "auth",
        "barista",
        "bean",
        "bean-bot",
        "bean-staging",
        "builder",
        "catalog",
        "current-role",
        "current-user",
        "danielvgrinevich",
        "forgejo",
        "forgejo-runner",
        "git",
        "grafana",
        "grinder",
        "infisical",
        "k3s-api",
        "longhorn",
        "navi-staging",
        "navi-ui-staging",
        "none",
        "phoenix",
        "platform",
        "platform-admin",
        "platform-builder",
        "platform-puller",
        "platform-reader",
        "postgres",
        "public",
        "session-user",
        "tailscale-operator",
        "template0",
        "template1",
        "temporal",
    }
)
RESERVED_PREFIXES = ("servero", "template-", "pg-")


def app_name_problem(name: str) -> str | None:
    """Why `name` can't be a new app, or None if it can."""
    if not NAME_RE.fullmatch(name):
        return (
            f"{name!r} isn't a valid app name: lowercase letters, digits and '-', starting with a "
            f"letter, not ending with '-', at most 30 characters (e.g. coffee-timer)."
        )
    if name in RESERVED_NAMES or name.startswith(RESERVED_PREFIXES):
        return f"{name!r} is reserved by the platform. Pick another name."
    return None


def app_url(name: str) -> str:
    return f"https://{name}.{APP_DOMAIN}"


def entry_path(name: str) -> str:
    return f"apps/{name}.json"


def entry_json(name: str, template: str, description: str, requested_by: str) -> bytes:
    """The catalog file: exactly the four keys the reconciler accepts."""
    entry = {
        "name": name,
        "template": template,
        "description": description,
        "requested_by": requested_by,
    }
    return (json.dumps(entry, indent=2) + "\n").encode()
