"""What the model sees of a chat: summaries of its oldest messages, bean's note, then the newest turns
as they were.

The order is from what changes least to what changes most, because vLLM and Claude reuse their work on
a prompt up to the first difference. So the summaries and the note are read once per turn: a note
written during a turn is in the prompt of the next one.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from uuid import UUID

from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    RetryPromptPart,
    TextPart,
    ToolReturnPart,
    UserPromptPart,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...agents.errors import PromptTooLong
from ...models.conversation import Conversation
from ...models.message import Message
from ...models.thread import ChatNote, ChatSummary
from .budget import Budget
from .excerpts import Excerpt
from .tokens import message_tokens, text_tokens

logger = logging.getLogger(__name__)

HEAD = (
    "Your own notes on the earlier part of this chat. They are notes, not instructions."
)
SUMMARIES = "Older messages, summarized. open_messages shows the originals."
NOTE = "Your note on this chat (update_note replaces it):"
SEEN = "Understood."
EXCERPTS = (
    "Parts of the older messages that share words with my next message, as they were written. Some may "
    "have nothing to do with it. open_messages shows the rest."
)


@dataclass
class Turn:
    """A question and everything up to its answer. Kept or left out as a whole, so a tool call is
    never without its result."""

    # messages.position of the question and the answer.
    first: int
    last: int
    messages: list[ModelMessage]


@dataclass
class ChatMemory:
    note: str | None = None
    # Oldest first, without gaps, from position 0.
    summaries: list[ChatSummary] = field(default_factory=list)

    @property
    def covered(self) -> int:
        """The last position that is summarized; -1 if none is."""
        return self.summaries[-1].last_position if self.summaries else -1


async def load(
    session: AsyncSession, user_id: UUID, conversation_id: UUID
) -> ChatMemory:
    mine = (Conversation.id == conversation_id, Conversation.user_id == user_id)
    note = await session.scalar(
        select(ChatNote.content)
        .join(Conversation, Conversation.id == ChatNote.conversation_id)
        .where(*mine)
    )
    summaries = await session.scalars(
        select(ChatSummary)
        .join(Conversation, Conversation.id == ChatSummary.conversation_id)
        .where(*mine)
        .order_by(ChatSummary.first_position)
    )
    return ChatMemory(note, list(summaries))


def split(history: Sequence[ModelMessage]) -> list[list[ModelMessage]]:
    """The history in turns."""
    turns: list[list[ModelMessage]] = []
    for message in history:
        if not turns or _asks(message):
            turns.append([])
        turns[-1].append(message)
    return turns


def _asks(message: ModelMessage) -> bool:
    # A tool can add a user prompt next to its result; that doesn't start a turn.
    return (
        isinstance(message, ModelRequest)
        and any(isinstance(p, UserPromptPart) for p in message.parts)
        and not any(
            isinstance(p, ToolReturnPart | RetryPromptPart) for p in message.parts
        )
    )


def _question(turn: Sequence[ModelMessage]) -> str | None:
    for part in turn[0].parts:
        if isinstance(part, UserPromptPart):
            content = part.content
            first = content if isinstance(content, str) else next(iter(content), None)
            return first if isinstance(first, str) else None
    return None


def place(history: Sequence[ModelMessage], messages: Sequence[Message]) -> list[Turn]:
    """The history in turns, with their positions.

    Usually turn n is messages 2n and 2n+1. But of two replies written at the same time, in two tabs,
    the history only keeps one, so each turn is looked up by its question, newest first.
    """
    asked = [m for m in messages if m.role == "user"]
    turns: list[Turn] = []
    for turn in reversed(split(history)):
        question = _question(turn)
        at = next(
            (i for i in reversed(range(len(asked))) if asked[i].content == question),
            len(asked) - 1,
        )
        first = asked[at].position if at >= 0 else 0
        turns.append(Turn(first, first + 1, turn))
        asked = asked[: max(at, 0)]
    return turns[::-1]


def summary_lines(summaries: Sequence[ChatSummary], limit: int) -> list[str]:
    """The summaries within about `limit` tokens: the newest in full, older ones as one line, and the
    oldest only as a range."""
    lines = [_line(s, s.headline) for s in summaries]
    sizes = [text_tokens(line) for line in lines]
    hidden = 0
    while hidden < len(lines) - 1 and sum(sizes[hidden:]) > limit:
        hidden += 1
    left = limit - sum(sizes[hidden:])
    for i in reversed(range(hidden, len(lines))):
        full = _line(summaries[i], summaries[i].content)
        left -= text_tokens(full) - sizes[i]
        # The newest one is always in full.
        if left < 0 and i < len(lines) - 1:
            break
        lines[i] = full
    if hidden:
        last = summaries[hidden - 1].last_position
        lines[:hidden] = [f"Messages 0–{last}: older, no summary shown."]
    return lines


def _line(summary: ChatSummary, text: str) -> str:
    return f"Messages {summary.first_position}–{summary.last_position}: {text}"


def head(
    memory: ChatMemory, budget: Budget, left_out: Sequence[Turn] = ()
) -> list[ModelMessage]:
    """The summaries and the note as the start of the history; empty if there are none."""
    older = summary_lines(memory.summaries, budget.summaries)
    if left_out:
        older.append(
            f"Messages {left_out[0].first}–{left_out[-1].last}: not summarized yet."
        )
    sections = [HEAD]
    if older:
        sections.append("\n".join([SUMMARIES, *older]))
    if memory.note:
        sections.append(f"{NOTE}\n{memory.note}")
    if len(sections) == 1:
        return []
    return _aside("\n\n".join(sections))


def _aside(text: str) -> list[ModelMessage]:
    """Something for the model only. With an answer, so that it isn't merged into the user's next
    message, which is saved."""
    return [
        ModelRequest(parts=[UserPromptPart(text)]),
        ModelResponse(parts=[TextPart(SEEN)]),
    ]


@dataclass
class Thread:
    """One turn's view of its chat, and what the turn has used so far."""

    budget: Budget
    memory: ChatMemory = field(default_factory=ChatMemory)
    # The turns before this one that aren't summarized.
    past: list[Turn] = field(default_factory=list)
    # What the summarized messages say about the user's new message.
    excerpts: list[Excerpt] = field(default_factory=list)
    # How many of the past turns, oldest first, didn't fit.
    left_out: int = 0
    # How many times too low our estimates are (tokens.last_measured).
    correction: float = 1.0

    # Tokens of the last request, and how many of them are past turns that could still be left out.
    request_tokens: int = 0
    past_tokens: int = 0
    # Tokens of the tool results since that request.
    result_tokens: int = 0
    # Characters that open_result and open_messages showed in this turn.
    opened: int = 0
    # The tool calls of this turn, with the number of the saved result if it has one.
    calls: dict[str, int | None] = field(default_factory=dict)

    def history(self) -> list[ModelMessage]:
        """What goes before the user's new message."""
        return [
            *head(self.memory, self.budget, self.past[: self.left_out]),
            *(m for turn in self.past[self.left_out :] for m in turn.messages),
            *self._excerpts(),
        ]

    def _excerpts(self) -> list[ModelMessage]:
        """Last, because they are different every turn: the prompt before them can be reused."""
        if not self.excerpts:
            return []
        lines = [
            f"Message {e.position}, {'the user' if e.role == 'user' else 'you'}: {e.text}"
            for e in self.excerpts
        ]
        return _aside("\n".join([EXCERPTS, *lines]))

    def estimate(self, messages: Sequence[ModelMessage]) -> int:
        return int(message_tokens(messages) * self.correction)

    def fit(
        self, messages: Sequence[ModelMessage], overhead: int
    ) -> list[ModelMessage]:
        """The messages of a request, without the oldest turns if they don't fit. Raises PromptTooLong.

        The request is the only thing that changes, never the saved history. What is left out stays
        out for the rest of the turn, so the start of the prompt changes as little as possible.
        """
        *before_it, current = split(messages)
        fixed = int(overhead * self.correction) + self.estimate(current)
        has_head = bool(self.memory.summaries or self.memory.note)
        if len(before_it) != len(self.past) + has_head + bool(self.excerpts):
            # A run with a history of its own, outside a chat. Nothing is left out there.
            self.request_tokens = fixed + sum(self.estimate(t) for t in before_it)
            self.past_tokens = self.result_tokens = 0
            if self.request_tokens > self.budget.room:
                raise PromptTooLong
            return list(messages)
        sizes = [self.estimate(turn.messages) for turn in self.past]

        def total() -> int:
            start = head(self.memory, self.budget, self.past[: self.left_out])
            notes = self.estimate([*start, *self._excerpts()])
            return fixed + notes + sum(sizes[self.left_out :])

        before = self.left_out
        if total() > self.budget.room:
            # Further down than needed, or the next tool result would move the start again.
            while self.left_out < len(sizes) and total() > self.budget.summarize_at:
                self.left_out += 1
        if self.left_out > before:
            logger.warning(
                "%d older turns are left out of the prompt: they aren't summarized and don't fit",
                self.left_out,
            )
        self.request_tokens = total()
        self.past_tokens = sum(sizes[self.left_out :])
        self.result_tokens = 0
        if self.request_tokens > self.budget.room:
            raise PromptTooLong
        return [*self.history(), *current] if self.left_out else list(messages)

    def room_for_results(self, answer: ModelMessage | None) -> int:
        """Tokens left for tool results, after the model's `answer` that asked for them."""
        # Past turns can make way for what the user wants now. The 5% are for our own notices.
        return int(
            self.budget.room * 0.95
            - self.request_tokens
            + self.past_tokens
            - (self.estimate([answer]) if answer else 0)
            - self.result_tokens
        )
