"""Shortens a long chat: its oldest messages get a summary that stands in for them in the prompt.

The messages and the saved history stay as they are. `summarize` needs nothing from the turn that
calls it, so a background job could call it as well.
"""

import asyncio
import logging
import re
from collections.abc import Sequence
from uuid import UUID

from pydantic_ai.messages import (
    ModelResponse,
    RetryPromptPart,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models import Model
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...agents.llms import Provider
from ...agents.summarizer import Summary, summarize_messages
from ...core.database import Sessions
from ...models.conversation import Conversation
from ...models.thread import ChatSummary
from . import conversations as conversation_service
from . import thread as thread_service
from .budget import Budget
from .constants import (
    MAX_HEADLINE_CHARS,
    MAX_RESULTS_NAMED,
    SUMMARIZE_TIMEOUT_SECONDS,
    SUMMARIZED_CALL_CHARS,
    SUMMARIZED_RESULT_CHARS,
)
from .conversations import ConversationNotFound
from .thread import Turn
from .tokens import last_measured, message_tokens, text_tokens

logger = logging.getLogger(__name__)

# How a preview starts (agents/tools/thread.py).
RESULT_LABEL = re.compile(r"\[Result (\d+) from ")


async def summarize(
    sessions: Sessions,
    user_id: UUID,
    conversation_id: UUID,
    model: Model,
    provider: Provider,
    budget: Budget,
) -> None:
    """Summarize the oldest messages if the chat's next prompt would be too long. Use the chat's own
    model, so a chat with a local model stays local.

    Fails open: a problem is logged, and the next turn tries again. Until then, messages that don't fit
    are left out of the prompt (Thread.fit). Every finished summary is kept.
    """
    try:
        async with asyncio.timeout(SUMMARIZE_TIMEOUT_SECONDS):
            async with sessions.begin() as session:
                conv = await conversation_service.require(
                    session, user_id, conversation_id
                )
                memory = await thread_service.load(session, user_id, conversation_id)
            correction, overhead = last_measured(conv.model_history)
            fixed = overhead + message_tokens(thread_service.head(memory, budget))
            turns = [
                t
                for t in thread_service.place(conv.model_history, conv.messages)
                if t.first > memory.covered
            ]
            first = memory.covered + 1
            for group in _groups(_oldest(turns, fixed, correction, budget), budget):
                # No transaction is open while the model works.
                summary = await summarize_messages(
                    model,
                    provider,
                    _clip(_transcript(group), _chars(group, budget)),
                    budget.summary_chars,
                )
                async with sessions.begin() as session:
                    await _save(
                        session, user_id, conversation_id, first, group, summary, budget
                    )
                first = group[-1].last + 1
    except ConversationNotFound:
        logger.info("chat %s was deleted before it was summarized", conversation_id)
    except Exception:
        logger.exception("summarizing failed (conversation %s)", conversation_id)


def _oldest(
    turns: Sequence[Turn], fixed: int, correction: float, budget: Budget
) -> Sequence[Turn]:
    """The turns to summarize: none while the prompt is short enough."""
    sizes = [message_tokens(t.messages) * correction for t in turns]
    total = fixed * correction + sum(sizes)
    if total <= budget.summarize_at:
        return []
    count = 0
    # The newest turn stays as it was, because the next message is probably about it...
    while count < len(turns) - 1 and total > budget.summarize_down_to:
        total -= sizes[count]
        count += 1
    # ...unless it is too long by itself.
    return turns if total > budget.summarize_at else turns[:count]


def _groups(turns: Sequence[Turn], budget: Budget) -> list[list[Turn]]:
    """One summary each."""
    groups: list[list[Turn]] = []
    size = 0
    for turn in turns:
        tokens = text_tokens(_transcript([turn]))
        if not groups or size + tokens > budget.summarized_at_once:
            groups.append([])
            size = 0
        groups[-1].append(turn)
        size += tokens
    return groups


def _transcript(turns: Sequence[Turn]) -> str:
    lines: list[str] = []
    for turn in turns:
        for message in turn.messages:
            for part in message.parts:
                if isinstance(part, UserPromptPart):
                    texts = (
                        [part.content]
                        if isinstance(part.content, str)
                        else [c for c in part.content if isinstance(c, str)]
                    )
                    lines.append(f"Message {turn.first}, the user: {' '.join(texts)}")
                elif isinstance(part, TextPart) and isinstance(message, ModelResponse):
                    lines.append(f"Message {turn.last}, the assistant: {part.content}")
                elif isinstance(part, ToolCallPart):
                    args = _clip(part.args_as_json_str(), SUMMARIZED_CALL_CHARS)
                    lines.append(f"The assistant called {part.tool_name} with {args}")
                elif isinstance(part, ToolReturnPart):
                    text = _clip(part.model_response_str(), SUMMARIZED_RESULT_CHARS)
                    lines.append(f"{part.tool_name} answered: {text}")
                elif isinstance(part, RetryPromptPart):
                    lines.append("The call failed.")
    return "\n\n".join(lines)


def _chars(group: Sequence[Turn], budget: Budget) -> int:
    """How much of the transcript fits. Only a single very long turn is ever more than that."""
    text = _transcript(group)
    return int(len(text) * min(1, budget.summarized_at_once / text_tokens(text)))


def _clip(text: str, limit: int) -> str:
    """The start and the end, if it is too long."""
    if len(text) <= limit:
        return text
    return f"{text[: limit * 2 // 3]} [… cut …] {text[len(text) - limit // 3 :]}"


def _results(group: Sequence[Turn]) -> str:
    """Which saved results these turns have, so bean can still find them."""
    numbers = [
        found[1]
        for turn in group
        for message in turn.messages
        for part in message.parts
        if isinstance(part, ToolReturnPart)
        and isinstance(part.content, str)
        and (found := RESULT_LABEL.match(part.content))
    ]
    if not numbers:
        return ""
    more = ", …" if len(numbers) > MAX_RESULTS_NAMED else ""
    return f" (Saved results: {', '.join(numbers[:MAX_RESULTS_NAMED])}{more})"


async def _save(
    session: AsyncSession,
    user_id: UUID,
    conversation_id: UUID,
    first: int,
    group: Sequence[Turn],
    summary: Summary,
    budget: Budget,
) -> None:
    content = " ".join(summary.summary.replace("\x00", "").split())
    headline = " ".join(summary.headline.replace("\x00", "").split())
    if not content or not headline:
        raise ValueError("the model wrote an empty summary")
    mine = await session.scalar(
        select(Conversation.id)
        .where(Conversation.id == conversation_id, Conversation.user_id == user_id)
        .with_for_update()
    )
    if mine is None:
        raise ConversationNotFound(conversation_id)
    covered = await session.scalar(
        select(func.max(ChatSummary.last_position)).where(
            ChatSummary.conversation_id == conversation_id
        )
    )
    if (-1 if covered is None else covered) != first - 1:
        raise RuntimeError("another turn summarized these messages first")
    results = _results(group)
    session.add(
        ChatSummary(
            conversation_id=conversation_id,
            first_position=first,
            last_position=group[-1].last,
            content=_shorten(content, budget.summary_chars) + results,
            headline=_shorten(headline, MAX_HEADLINE_CHARS) + results,
        )
    )
    await session.flush()


def _shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"
