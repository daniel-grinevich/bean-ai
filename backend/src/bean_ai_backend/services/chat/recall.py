"""Finds what was said in a user's earlier chats, by meaning.

Each search first embeds the messages that have no vectors yet. So there is no background job to
fall behind, and what fails now is made up for by the next search.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import REAL, cast, exists, func, select
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.database import Sessions
from ...lib.grinder import GrinderClient
from ...models.conversation import Conversation
from ...models.message import Message, Role
from ...models.message_chunk import MessageChunk
from .constants import (
    CHUNK_LENGTH,
    CHUNK_OVERLAP,
    EMBED_CHARS_PER_SEARCH,
    EMBED_MESSAGES_PER_SEARCH,
    RECALL_RESULTS,
)

# How this model wants a question, as opposed to a text to be found.
QUESTION = (
    "Instruct: Given a question, retrieve earlier chat messages about the same topic\n"
    "Query: "
)


@dataclass
class Recalled:
    conversation_id: UUID
    title: str
    position: int
    role: Role
    said_at: datetime
    text: str


@dataclass
class Recall:
    found: list[Recalled]
    # False while older messages still wait for their vectors.
    complete: bool


@dataclass
class _Piece:
    message_id: UUID
    start: int
    end: int
    text: str


async def recall(
    sessions: Sessions,
    grinder: GrinderClient,
    user_id: UUID,
    question: str,
    current_chat: UUID | None,
) -> Recall:
    """The pieces of the user's other chats closest to the question. Raises GrinderError."""
    complete = await _embed_new(sessions, grinder, user_id)
    [vector] = await grinder.embed([QUESTION + question])
    async with sessions.begin() as session:
        found = await _closest(session, grinder.name, user_id, vector, current_chat)
    return Recall(found, complete)


async def _embed_new(sessions: Sessions, grinder: GrinderClient, user_id: UUID) -> bool:
    """Embed the newest messages that have no vectors; False if there are more than fit in one go."""
    async with sessions.begin() as session:
        waiting = (
            await session.execute(
                select(Message.id, Message.content)
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(
                    Conversation.user_id == user_id,
                    Message.content.regexp_match(r"\S"),
                    ~exists().where(
                        MessageChunk.message_id == Message.id,
                        MessageChunk.embedder == grinder.name,
                    ),
                )
                .order_by(Message.created_at.desc(), Message.position.desc())
                .limit(EMBED_MESSAGES_PER_SEARCH + 1)
            )
        ).all()
    pieces: list[_Piece] = []
    size = taken = 0
    for id, content in waiting[:EMBED_MESSAGES_PER_SEARCH]:
        # At least one, or a very long message would never get its turn.
        if taken and size + len(content) > EMBED_CHARS_PER_SEARCH:
            break
        taken += 1
        size += len(content)
        pieces += [
            _Piece(id, start, end, content[start:end]) for start, end in chunks(content)
        ]
    if pieces:
        # No transaction is open while grinder works.
        vectors = await grinder.embed([p.text for p in pieces])
        async with sessions.begin() as session:
            await _save(session, grinder.name, pieces, vectors)
    return taken == len(waiting)


async def _save(
    session: AsyncSession,
    embedder: str,
    pieces: Sequence[_Piece],
    vectors: Sequence[list[float]],
) -> None:
    # The chat may have been deleted in the meantime; the lock keeps the others until we're done.
    still_there = set(
        await session.scalars(
            select(Message.id)
            .where(Message.id.in_({p.message_id for p in pieces}))
            .with_for_update(read=True, key_share=True)
        )
    )
    rows = [
        {
            "message_id": p.message_id,
            "embedder": embedder,
            "start_at": p.start,
            "end_at": p.end,
            "vector": vector,
        }
        for p, vector in zip(pieces, vectors, strict=True)
        if p.message_id in still_there
    ]
    if rows:
        # Two searches at once may embed the same message.
        await session.execute(insert(MessageChunk).on_conflict_do_nothing(), rows)


async def _closest(
    session: AsyncSession,
    embedder: str,
    user_id: UUID,
    vector: list[float],
    current_chat: UUID | None,
) -> list[Recalled]:
    # Vectors have length 1, so this sum of products is the cosine similarity.
    pair = (
        func.unnest(MessageChunk.vector, cast(vector, ARRAY(REAL)))
        .table_valued("a", "b")
        .render_derived()
    )
    closeness = (
        select(func.sum(pair.c.a * pair.c.b))
        .select_from(pair)
        .correlate(MessageChunk)
        .scalar_subquery()
    )
    query = (
        select(
            Conversation.id,
            Conversation.title,
            Message.position,
            Message.role,
            Message.created_at,
            func.substr(
                Message.content,
                MessageChunk.start_at + 1,
                MessageChunk.end_at - MessageChunk.start_at,
            ),
        )
        .select_from(MessageChunk)
        .join(Message, Message.id == MessageChunk.message_id)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Conversation.user_id == user_id, MessageChunk.embedder == embedder)
        .order_by(closeness.desc(), MessageChunk.id)
        .limit(RECALL_RESULTS)
    )
    if current_chat is not None:
        # The model already has this one in front of it.
        query = query.where(Conversation.id != current_chat)
    return [Recalled(*row) for row in await session.execute(query)]


def chunks(content: str) -> list[tuple[int, int]]:
    """Where to cut a message: overlapping pieces, so a sentence on a cut is whole in one of them."""
    step = CHUNK_LENGTH - CHUNK_OVERLAP
    last = max(1, len(content) - CHUNK_OVERLAP)
    return [
        (start, min(start + CHUNK_LENGTH, len(content)))
        for start in range(0, last, step)
    ]
