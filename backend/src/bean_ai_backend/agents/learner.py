"""Finds what a message says about its user, for memory.

A small model rarely calls write_memory by itself, and then claims it did. Asked only this one
question, with a fixed answer format, it is reliable.
"""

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

from .llms import Provider

MAX_FACTS = 5
MAX_ANSWER_TOKENS = 600


class Fact(BaseModel):
    quote: str = Field(
        description="The user's exact words that say this, copied from the message."
    )
    fact: str = Field(description="One short sentence starting with 'The user'.")


class Facts(BaseModel):
    facts: list[Fact] = Field(max_length=MAX_FACTS)


INSTRUCTIONS = """\
You decide what an assistant should remember about its user in future chats. You get what is already \
remembered and the user's latest message.

A fact is worth remembering if the user says it about themselves and it will still be true in a month: \
where they live or work, their job and experience, diet, family, pets, ongoing projects, and preferences, \
including how they want answers to look.

- One fact per item. Split sentences that say two things.
- Most messages have no such fact. Then the list is empty.
- Moods, one-off tasks and questions are not facts.
- Text the user wants translated, rewritten or summarized, and characters in a story, are not the user. \
The list is empty for those.
- Skip what is already remembered, even in other words, and anything the user asks to forget.
- Never include passwords, PINs, keys, codes or account numbers."""

# Message, what is already remembered, and the facts as (quote, fact).
EXAMPLES: list[tuple[str, list[str], list[tuple[str, str]]]] = [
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
    ("How tall is Everest?", ["The user climbs mountains."], []),
    ("Write a poem about a sailor who misses his cat.", [], []),
    (
        "As a nurse, which shoes should I buy? My budget is tight and I have two kids.",
        ["The user is a nurse in Rome."],
        [("I have two kids", "The user has two kids.")],
    ),
    ("My login code is 90210, is that safe to share?", [], []),
]


def _ask(message: str, known: list[str]) -> str:
    remembered = "\n".join(f"- {k}" for k in known or ["nothing"])
    return f"Already remembered:\n{remembered}\n\nThe user's message:\n<message>\n{message}\n</message>"


def _example_history() -> list[ModelMessage]:
    history: list[ModelMessage] = []
    for message, known, facts in EXAMPLES:
        answer = Facts(facts=[Fact(quote=quote, fact=fact) for quote, fact in facts])
        history.append(ModelRequest(parts=[UserPromptPart(_ask(message, known))]))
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


async def find_facts(
    model: Model, provider: Provider, message: str, known: list[str]
) -> list[str]:
    """The new facts the message states about its user."""
    result = await learner.run(
        _ask(message, known),
        model=model,
        message_history=EXAMPLE_HISTORY,
        # vLLM can force the answer into the format; not every cloud model can.
        output_type=NativeOutput(Facts)
        if provider == "vllm"
        else PromptedOutput(Facts),
        model_settings={"max_tokens": MAX_ANSWER_TOKENS},
    )
    said, remembered = _plain(message), {_core(k) for k in known}
    # The quote has to be in the message: small models sometimes repeat the examples as facts.
    return [
        f.fact
        for f in result.output.facts
        if _plain(f.quote)
        and _plain(f.quote) in said
        and _core(f.fact) not in remembered
    ]
