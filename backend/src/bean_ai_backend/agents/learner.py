"""Finds what a message says about its user, for memory.

A small model rarely calls write_memory by itself, and then claims it did. Asked only this one
question, with a fixed answer format, it is reliable.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent, NativeOutput, PromptedOutput
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    UserPromptPart,
)
from pydantic_ai.models import Model

from ..services.memory.memories import KnownFact
from .ends import how_long, last_day
from .llms import Provider

MAX_FACTS = 5
MAX_ANSWER_TOKENS = 600


class End(BaseModel):
    quote: str = Field(
        description="The user's exact words that say when it ends, copied from the message."
    )
    last_day: date = Field(description="The last day it is true, as YYYY-MM-DD.")


class Fact(BaseModel):
    quote: str = Field(
        description="The user's exact words that say this, copied from the message."
    )
    fact: str = Field(
        description="One short sentence starting with 'The user', without the end date."
    )
    ends: End | None = Field(
        default=None, description="Only if the user says when this ends."
    )


class Facts(BaseModel):
    facts: list[Fact] = Field(max_length=MAX_FACTS)


@dataclass(frozen=True)
class FoundFact:
    content: str
    ends_on: date | None


INSTRUCTIONS = """\
You decide what an assistant should remember about its user in future chats. You get today's date, what \
is already remembered and the user's latest message.

A fact is worth remembering if the user says it about themselves and it will still be true in a month: \
where they live or work, their job and experience, diet, family, pets, ongoing projects, and preferences, \
including how they want answers to look. Something shorter, like a trip, only counts if the user says \
when it ends. Then fill in `ends`.

- One fact per item. Split sentences that say two things.
- Most messages have no such fact. Then the list is empty.
- Moods, one-off tasks and questions are not facts.
- Text the user wants translated, rewritten or summarized, and characters in a story, are not the user. \
The list is empty for those.
- Never guess when something ends. Without a day or date in the message, `ends` is null.
- Skip what is already remembered, even in other words, and anything the user asks to forget.
- Never include passwords, PINs, keys, codes or account numbers."""

# The day all the examples happen on: a Monday.
EXAMPLE_DAY = date(2026, 3, 2)
# Message, what is already remembered, and the facts as (quote, fact), or with an end as
# (quote, fact, (quote, last day)).
Example = tuple[str, str] | tuple[str, str, tuple[str, date]]
EXAMPLES: list[tuple[str, list[str], list[Example]]] = [
    (
        "Please remember I take my coffee black, and that my car is a blue Fiat.",
        [],
        [
            ("I take my coffee black", "The user takes their coffee black."),
            ("my car is a blue Fiat", "The user has a blue Fiat."),
        ],
    ),
    (
        "no emojis please, I can't stand them",
        [],
        [("no emojis please", "The user doesn't want emojis in answers.")],
    ),
    ("Say this in German: I work in Kyoto and I'm called Yumi.", [], []),
    (
        "I'm a nurse in Rome, on nights this month. How do I sleep better?",
        [],
        [("I'm a nurse in Rome", "The user is a nurse in Rome.")],
    ),
    ("Proofread this: My name is Jon and I sell boats in Oslo.", [], []),
    (
        "Always answer me in Spanish. And what's 15% of 80?",
        [],
        [("Always answer me in Spanish", "The user wants answers in Spanish.")],
    ),
    (
        "I'm staying in Porto until Thursday, where can I get good coffee?",
        ["The user takes their coffee black."],
        [
            (
                "I'm staying in Porto",
                "The user is in Porto.",
                ("until Thursday", date(2026, 3, 5)),
            )
        ],
    ),
    ("I'm in Berlin for a bit, what should I see?", [], []),
    ("How tall is Everest?", ["The user climbs mountains."], []),
    ("Write a poem about a sailor who misses his cat.", [], []),
    (
        "As a nurse, which shoes should I buy? My budget is tight and I have two kids.",
        ["The user is a nurse in Rome."],
        [("I have two kids", "The user has two kids.")],
    ),
    ("My login code is 90210, is that safe to share?", [], []),
]


def _calendar(today: date) -> str:
    """Today and the week after it, because small models count days wrong."""
    days = [today + timedelta(days=n) for n in range(1, 8)]
    coming = ", ".join(f"{d:%A} {d}" for d in days)
    return f"Today is {today:%A} {today}. Coming days: {coming}."


def _ask(message: str, known: list[str], today: date) -> str:
    remembered = "\n".join(f"- {k}" for k in known or ["nothing"])
    return (
        f"{_calendar(today)}\n\nAlready remembered:\n{remembered}\n\n"
        f"The user's message:\n<message>\n{message}\n</message>"
    )


def _example_fact(example: Example) -> Fact:
    match example:
        case (quote, fact, (end_quote, last_day)):
            ends = End(quote=end_quote, last_day=last_day)
            return Fact(quote=quote, fact=fact, ends=ends)
        case (quote, fact):
            return Fact(quote=quote, fact=fact)


def _example_history() -> list[ModelMessage]:
    history: list[ModelMessage] = []
    for message, known, facts in EXAMPLES:
        answer = Facts(facts=[_example_fact(f) for f in facts])
        ask = _ask(message, known, EXAMPLE_DAY)
        history.append(ModelRequest(parts=[UserPromptPart(ask)]))
        history.append(ModelResponse(parts=[TextPart(answer.model_dump_json())]))
    return history


EXAMPLE_HISTORY = _example_history()

# The model comes with each run: the one the user is chatting with.
learner = Agent(name="learner", instructions=INSTRUCTIONS)


def _plain(text: str) -> str:
    return " ".join(text.lower().split())


def _core(fact: str) -> str:
    """The fact without its wrapping: "The user lives in Lisbon." and "lives in Lisbon" are one fact."""
    core = _plain(fact).rstrip(".")
    for start in ("the user's ", "the user ", "user's ", "user "):
        core = core.removeprefix(start)
    return core


def with_end(content: str, ends_on: date | None) -> str:
    """A fact as models see it."""
    return f"{content} (until {ends_on:%A} {ends_on})" if ends_on else content


def _is_known(fact: FoundFact, known: list[KnownFact]) -> bool:
    """A fact that bean uses is news again when the user says it ends on another day."""
    return any(
        _core(k.content) == _core(fact.content)
        and (k.declined or fact.ends_on is None or fact.ends_on == k.ends_on)
        for k in known
    )


async def find_facts(
    model: Model, provider: Provider, message: str, known: list[KnownFact], today: date
) -> list[FoundFact]:
    """The new facts the message states about its user."""
    result = await learner.run(
        _ask(message, [with_end(k.content, k.ends_on) for k in known], today),
        model=model,
        message_history=EXAMPLE_HISTORY,
        # vLLM can force the answer into the format; not every cloud model can.
        output_type=NativeOutput(Facts)
        if provider == "vllm"
        else PromptedOutput(Facts),
        model_settings={"max_tokens": MAX_ANSWER_TOKENS},
    )
    said = _plain(message)

    def is_said(quote: str) -> bool:
        return bool(_plain(quote)) and _plain(quote) in said

    def end_of(fact: Fact) -> date | Literal["unknown"] | None:
        known_end = how_long(message, fact.quote, today)
        if known_end or not (fact.ends and is_said(fact.ends.quote)):
            return known_end
        return last_day(fact.ends.quote, today) or fact.ends.last_day

    # The quotes have to be in the message: small models sometimes repeat the examples as facts, or
    # make up an end. A made-up end is dropped and the fact kept. But a fact that ends at some unknown
    # time isn't saved, or it would stay true forever.
    found = [
        FoundFact(f.fact, end)
        for f in result.output.facts
        if is_said(f.quote) and (end := end_of(f)) != "unknown"
    ]
    return [f for f in found if not _is_known(f, known)]
