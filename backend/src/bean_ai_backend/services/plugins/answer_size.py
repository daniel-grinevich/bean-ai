"""Shortens structured answers. Plain text, like a file or a diff, stays whole: when it is too long,
agents/tools/thread.py saves it, and the model reads it in parts with open_result."""

import json

from .constants import LONG_TEXT, MAX_ANSWER_CHARS, NAMING_FIELDS, SHORT_TEXT


def fit(text: str) -> str:
    """The text, or a shorter version that says so if it is JSON. Saving that wouldn't help: it is one
    long line, and asking for less gives a better answer. Slow for a big text, so call it in a thread."""
    if len(text) <= MAX_ANSWER_CHARS:
        return text
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        return text
    if not isinstance(value, (dict, list)):
        return text
    # Ten issues from Forgejo are 46,000 characters, mostly details about their authors.
    text = json.dumps(_outline(value), ensure_ascii=False, separators=(",", ":"))
    notes = ["Long texts and nested details were shortened."]
    if len(text) > MAX_ANSWER_CHARS:
        notes.append(
            f"Cut off after {MAX_ANSWER_CHARS} of {len(text)} characters. "
            "Ask for less, like one item or a smaller page."
        )
        text = text[:MAX_ANSWER_CHARS]
    return f"{text}\n[{' '.join(notes)}]"


def _outline(value: dict[str, object] | list[object]) -> object:
    if isinstance(value, list):
        return [_thing(v, SHORT_TEXT) for v in value]
    # A page of results is often wrapped: {"data": [...]}.
    return {
        k: [_thing(item, SHORT_TEXT) for item in v]
        if isinstance(v, list)
        else _inner(v, LONG_TEXT)
        for k, v in value.items()
    }


def _thing(value: object, longest: int) -> object:
    if isinstance(value, dict):
        return {k: _inner(v, longest) for k, v in value.items()}
    return _inner(value, longest)


def _inner(value: object, longest: int) -> object:
    """A field of a thing: a nested thing only keeps what names it."""
    if isinstance(value, str) and len(value) > longest:
        return f"{value[:longest]}…"
    if isinstance(value, list):
        return [_inner(v, longest) for v in value]
    if isinstance(value, dict):
        return {
            k: _inner(v, SHORT_TEXT)
            for k, v in value.items()
            if k in NAMING_FIELDS and not isinstance(v, (dict, list))
        }
    return value
