"""Reads a service's own list of its endpoints: OpenAPI 3 or Swagger 2."""

import json
import logging
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from .base import Action, Argument, SourceError
from .constants import MAX_DESCRIPTION_CHARS, MAX_ENUM_VALUES

logger = logging.getLogger(__name__)

METHODS = ("get", "put", "post", "delete", "options", "head", "patch")
# The whole request body is one argument with this name.
BODY = "body"
MAX_REFS = 10

type Object = dict[str, object]


@dataclass(frozen=True)
class Field:
    """One argument and where it goes in the request."""

    argument: Argument
    place: Literal["path", "query", "body"]
    # A list in the query: a=1&a=2, or else a=1,2.
    repeat: bool = False


@dataclass(frozen=True)
class Operation:
    action: Action
    method: str
    path: str
    fields: tuple[Field, ...]


@dataclass(frozen=True)
class ApiList:
    # None when the list doesn't say, so the plugin's own URL is used.
    base_path: str | None
    operations: dict[str, Operation]


def parse(text: str, hide: Callable[[str], str]) -> ApiList:
    """Raises SourceError. `hide` takes the service's address out of what the model will read.
    Slow for a big list, so call it in a thread.
    """
    base_path = _base_path(_load(text))
    root = _load(hide(text))
    found = [
        operation
        for path, item in _object(root["paths"]).items()
        # Without the slash, the path could become part of the hostname.
        if path.startswith("/")
        for method in METHODS
        if (operation := _operation(root, path, _object(item), method))
    ]
    # With two of the same name, a read-only name could run the other one. So neither is used.
    names = Counter(o.action.name for o in found)
    if twice := sum(n > 1 for n in names.values()):
        logger.warning(
            "%s action names are in the service's list twice, skipped", twice
        )
    return ApiList(
        base_path=base_path,
        operations={o.action.name: o for o in found if names[o.action.name] == 1},
    )


def _load(text: str) -> Object:
    try:
        root = _object(json.loads(text))
    except (ValueError, RecursionError):
        root = {}
    if not isinstance(root.get("paths"), dict):
        raise SourceError("The service's list of actions isn't one bean can read.")
    return root


def _base_path(root: Object) -> str | None:
    """Only the path: the host in the list is ignored, so it can't send bean elsewhere."""
    base = root.get("basePath")
    if "openapi" in root:
        servers = _items(root.get("servers"))
        base = _object(servers[0]).get("url") if servers else None
    if not isinstance(base, str):
        return None
    try:
        path = urlsplit(base).path.strip("/")
    except ValueError:
        path = "{"
    if "{" in path:
        raise SourceError(
            "The service's list of actions has an address bean can't use."
        )
    return f"/{path}" if path else ""


def _operation(root: Object, path: str, item: Object, method: str) -> Operation | None:
    spec = _object(item.get(method))
    if not spec:
        return None
    # An operation's own parameter replaces the path's with the same name and place.
    parameters = {
        (p.get("name"), p.get("in")): p
        for raw in [*_items(item.get("parameters")), *_items(spec.get("parameters"))]
        if (p := _resolve(root, raw))
    }
    fields = [f for p in parameters.values() if (f := _field(root, p))]
    if body := _resolve(root, spec.get("requestBody")):
        content = _object(body.get("content"))
        schema = _object(content.get("application/json")).get("schema")
        fields.append(_body(root, schema, bool(body.get("required")), body))
    name = spec.get("operationId") or f"{method}_{path.strip('/').replace('/', '_')}"
    fields.sort(key=lambda f: not f.argument.required)
    return Operation(
        action=Action(
            name=str(name),
            description=_line(spec.get("summary") or spec.get("description")),
            arguments=tuple(f.argument for f in fields),
        ),
        method=method.upper(),
        path=path,
        fields=tuple(fields),
    )


def _field(root: Object, parameter: Object) -> Field | None:
    """None for headers, cookies and file uploads, which bean doesn't send."""
    place = parameter.get("in")
    if place == "body":
        return _body(
            root, parameter.get("schema"), bool(parameter.get("required")), parameter
        )
    if place not in ("path", "query"):
        return None
    if "openapi" in root:
        repeat = parameter.get("explode", True) is True
    else:
        repeat = parameter.get("collectionFormat") == "multi"
    return Field(
        Argument(
            name=str(parameter.get("name")),
            type=_type(root, parameter.get("schema") or parameter),
            required=place == "path" or bool(parameter.get("required")),
            description=_line(parameter.get("description")),
        ),
        "path" if place == "path" else "query",
        repeat,
    )


def _body(root: Object, schema: object, required: bool, about: Object) -> Field:
    description = _line(about.get("description"))
    return Field(
        Argument(BODY, _type(root, schema, expand=True), required, description), "body"
    )


def _type(root: Object, raw: object, expand: bool = False) -> str:
    """A schema in a few words. Only the body's own fields are spelled out, not what's in them."""
    schema = _resolve(root, raw)
    if options := _items(schema.get("enum")):
        return " | ".join(str(o) for o in options[:MAX_ENUM_VALUES])
    if variants := _items(schema.get("anyOf")) or _items(schema.get("oneOf")):
        names = [_type(root, v, expand) for v in variants]
        return " | ".join(dict.fromkeys(n for n in names if n != "null")) or "any"
    if expand and (properties := _object(schema.get("properties"))):
        needed = _items(schema.get("required"))
        listed = [
            f"{name}: {_type(root, p)}{' (required)' if name in needed else ''}"
            for name, p in properties.items()
        ]
        return f"object with {', '.join(listed)}"
    kind = schema.get("type")
    if isinstance(kind, list):
        return " | ".join(str(k) for k in kind if k != "null") or "any"
    if kind == "array":
        return f"list of {_type(root, schema.get('items'))}"
    return str(kind or ("object" if "properties" in schema else "any"))


def _resolve(root: Object, raw: object) -> Object:
    """Follow `$ref`s inside this document. Anything else it points at counts as unknown."""
    node = _object(raw)
    for _ in range(MAX_REFS):
        ref = node.get("$ref")
        if not isinstance(ref, str):
            return node
        target: object = root if ref.startswith("#/") else None
        for key in ref.removeprefix("#/").split("/"):
            target = _object(target).get(key.replace("~1", "/").replace("~0", "~"))
        node = _object(target)
    return {}


def _object(value: object) -> Object:
    return value if isinstance(value, dict) else {}


def _items(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _line(text: object) -> str:
    line = " ".join(str(text or "").split())
    if len(line) > MAX_DESCRIPTION_CHARS:
        line = f"{line[:MAX_DESCRIPTION_CHARS]}…"
    return line
