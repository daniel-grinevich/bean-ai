"""The text of a stored file, and reading it a piece at a time."""

import asyncio
from collections.abc import Iterator
from io import BytesIO
from itertools import islice

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from .constants import (
    LINE_CHARS,
    PDF,
    READ_CHARS,
    SEARCH_HITS,
    SEARCH_LINE_CHARS,
    SPLIT_CHARS,
    TEXT,
)


class UnreadablePdf(ValueError):
    pass


def _open(data: bytes) -> PdfReader:
    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted:
        raise UnreadablePdf("The PDF has a password.")
    return reader


def _count_pages(data: bytes) -> int:
    # pypdf also raises plain ValueErrors and the like on broken files.
    try:
        return len(_open(data).pages)
    except UnreadablePdf:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise UnreadablePdf("The PDF is damaged.") from e


def _pdf_text(data: bytes) -> str:
    pages = [page.extract_text().strip() for page in _open(data).pages]
    if not any(pages):
        return ""  # a scan: pictures of pages, without text
    return "\n".join(f"[page {n}]\n{text}" for n, text in enumerate(pages, start=1))


async def count_pages(data: bytes) -> int:
    """Raises UnreadablePdf."""
    return await asyncio.to_thread(_count_pages, data)


async def to_text(content_type: str, data: bytes) -> str | None:
    """The file's text; None if it has none (an image, or a scanned PDF)."""
    if content_type == TEXT:
        return data.decode()
    if content_type == PDF:
        return await asyncio.to_thread(_pdf_text, data) or None
    return None


# The functions below take up to seconds on the biggest files: call them with asyncio.to_thread.


def to_lines(text: str) -> Iterator[str]:
    start = 0
    while start < len(text):
        # Cut after a line break, so no line is split in two.
        end = text.find("\n", start + SPLIT_CHARS) + 1 or len(text)
        for line in text[start:end].splitlines():
            for i in range(0, max(len(line), 1), LINE_CHARS):
                yield line[i : i + LINE_CHARS]
        start = end


def count_lines(text: str) -> int:
    return sum(1 for _ in to_lines(text))


def read_lines(text: str, start: int, max_chars: int = READ_CHARS) -> str:
    """Numbered lines from `start`, as many as fit, and where to go on."""
    total = count_lines(text)
    if not 1 <= start <= total:
        return f"The file has lines 1 to {total}."
    shown: list[str] = []
    used = 0
    for number, line in enumerate(islice(to_lines(text), start - 1, None), start=start):
        entry = f"{number}: {line}"
        used += len(entry) + 1
        if used > max_chars:
            break
        shown.append(entry)
    end = start + len(shown) - 1
    more = f" Go on with start_line={end + 1}." if end < total else " That's the end."
    return "\n".join([*shown, f"(Lines {start} to {end} of {total}.{more})"])


def search_lines(text: str, query: str) -> str:
    """The numbered lines that contain `query`, ignoring case."""
    wanted = query.casefold().strip()
    if not wanted:
        return "Give a word or phrase to look for."
    hits = 0
    shown: list[str] = []
    for number, line in enumerate(to_lines(text), start=1):
        found = line.casefold().find(wanted)
        if found < 0:
            continue
        hits += 1
        if hits <= SEARCH_HITS:
            # Cut around the match, so a hit late in a long line is still visible.
            at = max(found - SEARCH_LINE_CHARS // 2, 0)
            shown.append(f"{number}: {line[at : at + SEARCH_LINE_CHARS]}")
    if not hits:
        return f"Nothing in the file contains {query!r}."
    if hits > SEARCH_HITS:
        shown.append(f"(The first {SEARCH_HITS} of {hits} matches.)")
    return "\n".join(shown)
