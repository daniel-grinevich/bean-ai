from dataclasses import dataclass
from typing import Protocol


class SourceError(Exception):
    """An action didn't work. The model reads the message, so it never holds a URL, key or header."""


@dataclass(frozen=True)
class Argument:
    name: str
    type: str
    required: bool
    description: str


@dataclass(frozen=True)
class Action:
    name: str
    description: str
    arguments: tuple[Argument, ...] = ()


class Source(Protocol):
    """One service's actions. A new kind of service is a new class with these two methods.

    Both raise SourceError. Neither checks who is asking: services/plugins/ does that first.
    """

    async def actions(self) -> list[Action]: ...

    async def call(self, action: str, args: dict[str, object]) -> str: ...
