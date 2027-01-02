"""Works out until when something is true, from the user's own words.

The model finds the words, but small models count days wrong: "until next Thursday" came out on a
Monday. So the common English ways to say it are worked out here. For anything else, like another
language, the model's day stands.
"""

import re
from calendar import monthrange
from datetime import date, timedelta
from typing import Literal

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = [
    *("january", "february", "march", "april", "may", "june", "july"),
    *("august", "september", "october", "november", "december"),
]
NUMBERS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight"]
NUMBERS += ["nine", "ten", "eleven", "twelve"]

_DAY = rf"(?P<day>{'|'.join(DAYS)})"
_MONTH = rf"(?P<month>{'|'.join(m[:3] + f'(?:{m[3:]})?' for m in MONTHS)})"
_NUMBER = rf"(?P<number>\d{{1,3}}|an?|{'|'.join(NUMBERS)})"
_UNTIL = r"\b(?:until|till?|through)\s+(?:the\s+)?"
_FOR = r"\bfor\s+(?:the\s+)?(?:next\s+|another\s+|about\s+)*"

_TOMORROW = re.compile(_UNTIL + r"(?P<word>today|tonight|tomorrow)\b")
_WEEKDAY = re.compile(_UNTIL + rf"(?P<which>next\s+|this\s+|coming\s+)?{_DAY}\b")
_PERIOD = re.compile(
    _UNTIL
    + r"end\s+of\s+(?:the\s+)?(?P<which>this\s+|next\s+)?(?P<unit>week|month|year)\b"
)
_DATE = re.compile(
    _UNTIL
    + rf"(?:(?P<before>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}"
    + rf"|{_MONTH.replace('<month>', '<month2>')}\s+(?P<after>\d{{1,2}})(?:st|nd|rd|th)?)\b"
    + r"(?:,?\s+(?P<year>20\d\d))?"
)
_LENGTH = re.compile(_FOR + rf"{_NUMBER}\s+(?P<unit>day|week|month|year)s?\b")

# It ends, but nobody knows when.
_VAGUE = re.compile(
    r"\b(?:temporarily|for (?:a|the) (?:(?:little|short|long) )?(?:bit|while|moment|time being)"
    r"|for now|for (?:a few|some|several|a couple(?: of)?) (?:more )?(?:days|weeks|months))\b"
)
# "I've been a nurse for a while" is about the past.
_SO_FAR = re.compile(r"(?:\b(?:been|have|has|had)\b|['’](?:ve|d)\b)")


def last_day(words: str, today: date) -> date | None:
    """The last day something is true, if the words say it in a way we know."""
    words = " ".join(words.lower().split())
    if found := _TOMORROW.search(words):
        return today + timedelta(days=found["word"] == "tomorrow")
    if found := _PERIOD.search(words):
        return _end_of(found["unit"], (found["which"] or "").strip() == "next", today)
    if found := _WEEKDAY.search(words):
        day = DAYS.index(found["day"])
        if (found["which"] or "").strip() == "next":
            # The one in next week, counted from Monday.
            return today + timedelta(days=7 - today.weekday() + day)
        # On a Friday, "until Friday" means the next one.
        return today + timedelta(days=(day - today.weekday() - 1) % 7 + 1)
    if found := _DATE.search(words):
        month = found["month"] or found["month2"]
        return _named(
            int(found["before"] or found["after"]),
            next(n for n, m in enumerate(MONTHS, start=1) if m.startswith(month[:3])),
            int(found["year"]) if found["year"] else None,
            today,
        )
    if found := _LENGTH.search(words):
        return _later(today, _count(found["number"]), found["unit"])
    return None


def how_long(message: str, quote: str, today: date) -> date | Literal["unknown"] | None:
    """When the thing the user says in `quote` ends: "unknown" if they only say that it will, None if
    they say nothing about it that we know."""
    message, quote = (" ".join(t.lower().split()) for t in (message, quote))
    at = message.find(quote)
    if not quote or at < 0:
        return None
    # The quote often stops before "for a bit", so read on to the end of its part of the sentence.
    rest = re.split(r"[,.;:!?]|\b(?:and|but|so)\b", message[at + len(quote) :])[0]
    clause = quote + rest
    if _SO_FAR.search(clause):
        return None
    if _VAGUE.search(clause):
        return "unknown"
    return last_day(clause, today)


def _count(number: str) -> int:
    if number in ("a", "an"):
        return 1
    return int(number) if number.isdigit() else NUMBERS.index(number)


def _end_of(unit: str, following: bool, today: date) -> date:
    if unit == "week":
        return today + timedelta(days=6 - today.weekday() + 7 * following)
    if unit == "year":
        return date(today.year + following, 12, 31)
    year, month = _month(today, int(following))
    return date(year, month, monthrange(year, month)[1])


def _later(start: date, count: int, unit: str) -> date:
    if unit in ("day", "week"):
        return start + timedelta(days=count * (7 if unit == "week" else 1))
    year, month = _month(start, count * (12 if unit == "year" else 1))
    return date(year, month, min(start.day, monthrange(year, month)[1]))


def _month(start: date, later: int) -> tuple[int, int]:
    months = start.month - 1 + later
    return start.year + months // 12, months % 12 + 1


def _named(day: int, month: int, year: int | None, today: date) -> date | None:
    try:
        named = date(year or today.year, month, day)
        # Without a year it is the next one: "until January 5th", said in December.
        if year is None and named < today:
            named = named.replace(year=today.year + 1)
    except ValueError:
        return None  # like June 31st
    return named
