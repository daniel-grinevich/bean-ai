"""Exceptions as text for the logs, without what people wrote.

Some libraries put the data they failed on in the message: Postgres quotes the row, Pydantic the
input, a model provider the request. For those only the kind of error is logged. Every other
exception keeps its message (fails open), because it is what explains a crash: when you add a
library whose errors quote their input, add it here.
"""

import re
import traceback
from collections.abc import Iterable

import psycopg
from fastapi.exceptions import ValidationException
from pydantic import ValidationError
from pydantic_ai.exceptions import ModelRetry, ToolFailedError, ToolRetryError
from sqlalchemy.exc import StatementError

HIDDEN = "(message hidden: it can quote a chat)"
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Postgres's DETAIL quotes the row. Up to SQLAlchemy's next line, or else to the end.
_POSTGRES_DETAIL = re.compile(r"DETAIL:.*?(?=\n\[SQL: |\Z)", re.DOTALL)
# Data exceptions, and errors raised in SQL functions: these quote a value in the message itself.
_QUOTING_SQLSTATES = ("22", "P0")


def scrub(text: str) -> str:
    """For text that is already put together, like the traceback of a failed startup."""
    return _EMAIL.sub("<email>", _POSTGRES_DETAIL.sub("DETAIL: (hidden)", text))


def error_message(exc: BaseException) -> str:
    """What to log instead of str(exc)."""
    if isinstance(exc, StatementError) and exc.orig is not None:
        return f"({type(exc.orig).__name__}) {error_message(exc.orig)}"
    if isinstance(exc, psycopg.Error) and exc.sqlstate:
        return _postgres_message(exc, exc.sqlstate)
    if isinstance(exc, ValidationError):
        problems = [(e["type"], e["loc"]) for e in exc.errors(include_input=False)]
        return f"{exc.title}: {_places(problems)}"
    if isinstance(exc, ValidationException):
        return _places([(e.get("type"), e.get("loc", ())) for e in exc.errors()])
    if isinstance(exc, (ModelRetry, ToolRetryError, ToolFailedError)):
        return HIDDEN
    # Pydantic AI's model errors, and the Anthropic and OpenAI errors they come from.
    if getattr(exc, "body", None) is not None:
        names = (
            "status_code",
            "model_name",
            "provider_error_type",
            "provider_error_code",
        )
        known = [f"{n}: {v}" for n in names if (v := getattr(exc, n, None)) is not None]
        return ", ".join([*known, HIDDEN])
    return scrub(str(exc))


def format_error(exc: BaseException) -> str:
    """Like Python's own traceback, with error_message() for the messages."""
    return "\n".join(_format(exc, set()))


def _format(exc: BaseException, seen: set[int]) -> list[str]:
    seen.add(id(exc))
    lines: list[str] = []
    before = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    if before is not None and id(before) not in seen:
        lines += [*_format(before, seen), "", "which led to:", ""]
    lines.append("Traceback (most recent call last):")
    lines.append("".join(traceback.format_tb(exc.__traceback__)).rstrip("\n"))
    kind = type(exc)
    lines.append(f"{kind.__module__}.{kind.__qualname__}: {error_message(exc)}")
    if isinstance(exc, BaseExceptionGroup):
        for number, inner in enumerate(exc.exceptions, 1):
            if id(inner) not in seen:
                lines += ["", f"error {number} in the group:", *_format(inner, seen)]
    return lines


def _postgres_message(exc: psycopg.Error, sqlstate: str) -> str:
    diag = exc.diag
    quotes = sqlstate.startswith(_QUOTING_SQLSTATES)
    message = HIDDEN if quotes else scrub(diag.message_primary or "")
    where = {
        "table": diag.table_name,
        "column": diag.column_name,
        "constraint": diag.constraint_name,
    }
    known = [f"{name}: {value}" for name, value in where.items() if value]
    return ", ".join([message, f"sqlstate: {sqlstate}", *known])


def _places(problems: Iterable[tuple[object, tuple[int | str, ...]]]) -> str:
    return ", ".join(f"{kind} at {'.'.join(map(str, loc))}" for kind, loc in problems)
