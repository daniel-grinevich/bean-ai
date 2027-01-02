"""Finds a user's chats by their title or by what was said in them."""

import re
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from ...models.conversation import Conversation
from ...models.message import Message
from .constants import SEARCH_RESULTS, SNIPPET_BEFORE, SNIPPET_LENGTH


@dataclass
class Match:
    conversation_id: UUID
    title: str
    updated_at: datetime
    # The newest message that matches; None if only the title does.
    position: int | None
    snippet: str | None


async def search(session: AsyncSession, user_id: UUID, query: str) -> list[Match]:
    """One match per chat: titles first, then the latest chats. Every word has to be in the title, or
    every word in one message; parts of words count, so it works while someone is still typing."""
    words = query.split()
    if not words:
        return []
    in_title = and_(*(Conversation.title.icontains(w, autoescape=True) for w in words))
    message = (
        select(Message.conversation_id, Message.position, Message.content)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(
            Conversation.user_id == user_id,
            *(Message.content.icontains(w, autoescape=True) for w in words),
        )
        .ext(distinct_on(Message.conversation_id))
        .order_by(Message.conversation_id, Message.position.desc())
        .subquery()
    )
    rows = await session.execute(
        select(
            Conversation.id,
            Conversation.title,
            Conversation.updated_at,
            message.c.position,
            message.c.content,
        )
        .outerjoin(message, message.c.conversation_id == Conversation.id)
        .where(
            Conversation.user_id == user_id,
            or_(in_title, message.c.position.is_not(None)),
        )
        .order_by(in_title.desc(), Conversation.updated_at.desc())
        .limit(SEARCH_RESULTS)
    )
    return [
        Match(id, title, updated_at, position, content and _snippet(content, words[0]))
        for id, title, updated_at, position, content in rows
    ]


def _snippet(content: str, word: str) -> str:
    """The part of the message around the word, on one line."""
    text = " ".join(content.split())
    found = re.search(re.escape(word), text, re.IGNORECASE)
    start = max(0, found.start() - SNIPPET_BEFORE) if found else 0
    if start:
        # Not from the middle of a word.
        start = text.find(" ", start, found.start() if found else None) + 1 or start
    end = start + SNIPPET_LENGTH
    return f"{'…' if start else ''}{text[start:end]}{'…' if end < len(text) else ''}"
