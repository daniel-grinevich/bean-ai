"""Calls a service through its own OpenAPI or Swagger 2 list.

The address and login come from bean's settings, never from the service's list or the model. Every
failure is a SourceError without the address, the login or the arguments.
"""

import asyncio
import codecs
import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Literal, Self
from urllib.parse import quote, urlsplit

import httpx

from .api_list import ApiList, Operation, parse
from .base import Action, SourceError
from .constants import (
    CALL_SECONDS,
    LIST_MAX_AGE_SECONDS,
    MAX_ANSWER_BYTES,
    MAX_ERROR_CHARS,
    MAX_LIST_BYTES,
    MAX_REDIRECTS,
    TIMEOUT_SECONDS,
)

logger = logging.getLogger(__name__)

_PLACEHOLDER = re.compile(r"\{([^{}]+)\}")
_ANY_URL = re.compile(r"https?://\S+", re.IGNORECASE)
_URL_KEY = re.compile(r"(?:^|_)url$|U(?:rl|RL)$")

_OWN_LINKS = frozenset({"url", "html_url"})
# With a dot, so never a bare name that is also a word.
_HOST = re.compile(r"https?://([^/?#@]+\.[^/?#@]+)", re.IGNORECASE)

UNREACHABLE = "The service can't be reached right now. Try again later."


@dataclass(frozen=True)
class Answer:
    status: int
    data: bytes
    # Whether there was more than bean reads.
    cut: bool
    is_json: bool


type Query = list[tuple[str, str | int | float | bool | None]]


class OpenApiSource:
    def __init__(
        self,
        base_url: str,
        list_path: str,
        *,
        token: str | None = None,
        token_type: Literal["Bearer", "token"] = "Bearer",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        parts = urlsplit(base_url)
        self._origin = f"{parts.scheme}://{parts.netloc}"
        self._path = parts.path.rstrip("/")
        self._list_url = f"{base_url.rstrip('/')}{list_path}"
        secrets = [self._origin, *([token] if token else [])]
        # Not a bare name like "forgejo", which is also just a word.
        if "." in parts.netloc or ":" in parts.netloc:
            secrets.append(parts.netloc)
        self._secrets = re.compile("|".join(map(re.escape, secrets)), re.IGNORECASE)
        self._http = httpx.AsyncClient(
            headers={"Authorization": f"{token_type} {token}"} if token else None,
            timeout=TIMEOUT_SECONDS,
            follow_redirects=False,
            transport=transport,
        )
        self._list: ApiList | None = None
        self._list_expires = 0.0
        self._list_lock = asyncio.Lock()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._http.aclose()

    async def actions(self) -> list[Action]:
        return [o.action for o in (await self._api()).operations.values()]

    async def call(self, action: str, args: dict[str, object]) -> str:
        api = await self._api()
        operation = api.operations.get(action)
        if operation is None:
            raise SourceError("There is no action with that name.")
        base = self._path if api.base_path is None else api.base_path
        try:
            path, query, body = _fill(operation, args)
            request = self._http.build_request(
                operation.method,
                f"{self._origin}{base}{path}",
                params=query or None,
                json=body,
            )
        except (UnicodeError, httpx.InvalidURL):
            raise SourceError(
                "An argument has characters that can't be sent."
            ) from None
        # The arguments are checked already; this holds even if that check has a bug.
        if not self._inside(request.url, base):
            raise SourceError("These arguments lead outside of this service's actions.")
        answer = await self._send(request, base, MAX_ANSWER_BYTES)
        if answer.status >= 400:
            raise SourceError(self._refusal(answer.status, answer.data))
        # Reading and cleaning a big answer takes long enough to hold up other chats.
        return await asyncio.to_thread(self._readable, answer)

    def _inside(self, url: httpx.URL, base: str) -> bool:
        origin = httpx.URL(self._origin)
        same = (url.scheme, url.host, url.port) == (
            origin.scheme,
            origin.host,
            origin.port,
        )
        return same and url.raw_path.decode("ascii").startswith(f"{base}/")

    async def _api(self) -> ApiList:
        async with self._list_lock:
            if self._list is None or time.monotonic() >= self._list_expires:
                try:
                    self._list = await self._fetch_list()
                except SourceError as e:
                    if self._list is None:
                        raise
                    # Fails open to the old list: it only says how to ask, not who may.
                    logger.warning("using a plugin's old list of actions: %s", e)
                self._list_expires = time.monotonic() + LIST_MAX_AGE_SECONDS
            return self._list

    async def _fetch_list(self) -> ApiList:
        request = self._http.build_request("GET", self._list_url)
        answer = await self._send(request, "", MAX_LIST_BYTES)
        if answer.status >= 400 or answer.cut:
            why = "it is too big" if answer.cut else f"HTTP {answer.status}"
            raise SourceError(f"The service didn't give its list of actions ({why}).")
        text = answer.data.decode("utf-8", errors="replace")
        return await asyncio.to_thread(parse, text, self._hide)

    async def _send(self, request: httpx.Request, base: str, max_bytes: int) -> Answer:
        try:
            async with asyncio.timeout(CALL_SECONDS):
                for _ in range(MAX_REDIRECTS + 1):
                    response = await self._http.send(request, stream=True)
                    try:
                        if response.next_request is None:
                            data, cut = await _read(response, max_bytes)
                            kind = response.headers.get("Content-Type", "")
                            return Answer(
                                response.status_code, data, cut, "json" in kind.lower()
                            )
                    finally:
                        await response.aclose()
                    # Forgejo redirects a renamed repository. Never to another host, which would
                    # learn what was asked, and never for a change.
                    request = response.next_request
                    if request.method != "GET" or not self._inside(request.url, base):
                        raise SourceError(
                            "The service sent bean to another place, which bean doesn't follow."
                        )
        # Without the error itself in the log, which can hold the address.
        except (httpx.HTTPError, httpx.InvalidURL, TimeoutError) as e:
            logger.warning("a plugin's service can't be reached: %s", type(e).__name__)
            raise SourceError(UNREACHABLE) from None
        raise SourceError("The service kept sending bean to another place.")

    def _hide(self, text: str) -> str:
        return self._secrets.sub("(hidden)", text)

    def _refusal(self, status: int, data: bytes) -> str:
        if status >= 500:
            return (
                f"The service has a problem right now (HTTP {status}). Try again later."
            )
        if status == 401:
            return "The service didn't accept bean's login. An admin has to check it."
        try:
            body = json.loads(data)
        except (ValueError, RecursionError):
            body = None
        reason = ""
        if isinstance(body, dict):
            # Forgejo says `message`, FastAPI and Django REST say `detail`.
            reason = str(body.get("message") or body.get("detail") or "")
        reason = _ANY_URL.sub("(hidden)", self._hide(reason))[:MAX_ERROR_CHARS]
        return f"The service refused this (HTTP {status}). {reason}".strip()

    def _readable(self, answer: Answer) -> str:
        if not answer.data:
            return "It worked. The service sent nothing back."
        try:
            # A cut can land inside a character, which isn't an error.
            text = codecs.getincrementaldecoder("utf-8")().decode(
                answer.data, final=not answer.cut
            )
        except UnicodeDecodeError:
            text = "\0"
        if "\0" in text:
            raise SourceError(
                "The answer is a file that isn't text, so bean can't read it."
            )
        # Like a diff, or a file. A file can hold JSON too, and has to arrive unchanged.
        if not answer.is_json:
            return self._hide(text)
        try:
            value = json.loads(text)
        except (ValueError, RecursionError):
            # Not passed on as it is: the addresses in it can't be found.
            raise SourceError(
                "The answer is too big or damaged. Ask for less, like a smaller page."
            ) from None
        hosts: set[str] = set()
        cleaned = _clean(value, hosts)
        text = json.dumps(cleaned, ensure_ascii=False, separators=(",", ":"))
        for host in hosts:
            text = text.replace(host, "(hidden)")
        return self._hide(text)


async def _read(response: httpx.Response, max_bytes: int) -> tuple[bytes, bool]:
    data = bytearray()
    async for chunk in response.aiter_bytes():
        data += chunk
        if len(data) > max_bytes:
            return bytes(data[:max_bytes]), True
    return bytes(data), False


def _clean(value: object, hosts: set[str]) -> object:
    """Without empty fields and links. Puts the hosts of a thing's own links in `hosts`: a service's
    public name can differ from the address in bean's settings, and also be in an email address.
    """
    if isinstance(value, list):
        return [_clean(v, hosts) for v in value]
    if not isinstance(value, dict):
        return value
    kept: dict[str, object] = {}
    for key, field in value.items():
        if isinstance(field, str) and _URL_KEY.search(key):
            if key in _OWN_LINKS and (match := _HOST.match(field)):
                hosts.add(match[1])
        elif key != "_links" and field is not None and field != "":
            kept[key] = _clean(field, hosts)
    return kept


def _fill(operation: Operation, args: dict[str, object]) -> tuple[str, Query, object]:
    """The path, query and body for these arguments. Raises SourceError when they don't fit."""
    known = {f.argument.name for f in operation.fields}
    if unknown := sorted(args.keys() - known):
        raise SourceError(
            f"This action doesn't take {', '.join(unknown)}. "
            f"It takes: {', '.join(sorted(known)) or 'nothing'}."
        )
    given = {name: value for name, value in args.items() if value is not None}
    needed = (f.argument.name for f in operation.fields if f.argument.required)
    if missing := [name for name in needed if name not in given]:
        raise SourceError(f"These arguments are missing: {', '.join(missing)}.")

    in_path: dict[str, str] = {}
    query: Query = []
    body: object = None
    for field in operation.fields:
        name = field.argument.name
        if name not in given:
            continue
        value = given[name]
        if field.place == "path":
            in_path[name] = _segment(name, value)
        elif field.place == "body":
            body = value
        elif isinstance(value, list):
            texts = [_text(name, v) for v in value]
            query += [(name, t) for t in (texts if field.repeat else [",".join(texts)])]
        else:
            query.append((name, _text(name, value)))

    if undeclared := set(_PLACEHOLDER.findall(operation.path)) - in_path.keys():
        raise SourceError(
            f"The service's list doesn't explain {', '.join(sorted(undeclared))}, "
            "so bean can't use this action."
        )
    path = _PLACEHOLDER.sub(lambda m: in_path[m[1]], operation.path)
    # Two harmless arguments next to each other can still make a "..".
    if _climbs(path):
        raise SourceError("These arguments lead outside of this action.")
    return path, query, body


def _text(name: str, value: object) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (str, int, float)):
        return str(value)
    raise SourceError(f"{name} has to be text or a number.")


def _segment(name: str, value: object) -> str:
    """One piece of the path. Its slashes are escaped, and it can't climb out with `..`."""
    text = _text(name, value)
    # Some servers unescape %2F before they resolve "..", so escaping alone isn't enough.
    if not text or _climbs(text):
        raise SourceError(f"{name} can't be empty or have . or .. as a part.")
    return quote(text, safe="")


def _climbs(path: str) -> bool:
    return any(part in (".", "..") for part in re.split(r"[/\\]", path))
