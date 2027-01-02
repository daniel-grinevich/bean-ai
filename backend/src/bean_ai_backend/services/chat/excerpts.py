"""Finds what the summarized part of a chat says about the user's new message.

A summary drops details, and a small model answers without opening the originals. So bean looks them up
before every turn. It compares words, here and not with an embedder: that would send the messages of a
private chat to the cloud.
"""

import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from ...models.message import Message, Role
from .constants import EXCERPT_CHARS, EXCERPTS, PIECE_CHARS, STEM_CHARS


@dataclass(frozen=True)
class Excerpt:
    position: int
    role: Role
    text: str


def find(
    messages: Sequence[Message], question: str, chars: int = EXCERPT_CHARS
) -> list[Excerpt]:
    """The pieces that share the most telling words with the question, in the order of the chat."""
    asked = set(_stems(question))
    pieces: dict[str, Excerpt] = {}
    for message in messages:
        for text in _pieces(message.content):
            # Something said many times is one piece, the newest.
            pieces[text] = Excerpt(message.position, message.role, text)
    found = [
        (piece, asked.intersection(_stems(piece.text))) for piece in pieces.values()
    ]
    often = Counter(stem for _, stems in found for stem in stems)
    # A word that is everywhere, like "the", says nothing. In a handful of pieces that can't be told.
    weights = {
        stem: math.log(len(found) / count)
        for stem, count in often.items()
        if count <= max(1, len(found) / 4)
    }
    scored = [(sum(weights.get(s, 0) for s in stems), piece) for piece, stems in found]
    best = sorted(
        (s for s in scored if s[0] > 0), key=lambda s: (-s[0], -s[1].position)
    )
    chosen: list[Excerpt] = []
    for _, piece in best[:EXCERPTS]:
        chars -= len(piece.text)
        if chars < 0:
            break
        chosen.append(piece)
    return sorted(chosen, key=lambda e: e.position)


def _stems(text: str) -> list[str]:
    """Words, cut short so that "gasket" finds "gaskets". Anything with a digit stays whole."""
    words = re.findall(r"\w+(?:[-.]\w+)*", text.casefold())
    return [
        w if any(c.isdigit() for c in w) else w[:STEM_CHARS]
        for w in words
        if len(w) > 1 or w.isdigit()
    ]


def _pieces(content: str) -> list[str]:
    """A message in pieces of a few sentences or lines."""
    pieces: list[str] = []
    for part in re.split(r"(?<=[.!?])\s+|\n+", content):
        part = " ".join(part.split())
        while part:
            start, part = part[:PIECE_CHARS], part[PIECE_CHARS:]
            if pieces and len(pieces[-1]) + len(start) < PIECE_CHARS:
                pieces[-1] += f" {start}"
            else:
                pieces.append(start)
    return pieces
