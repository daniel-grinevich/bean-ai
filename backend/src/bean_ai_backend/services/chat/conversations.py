"""Conversations and their messages, always scoped to one user.

The caller owns the unit of work (`async with sessions.begin() as session:`). Another user's
conversation behaves exactly like one that doesn't exist.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic_ai.messages import ModelMessage
from sqlalchemy import delete as sql_delete
from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ...models.artifact import Artifact, MessageArtifact
from ...models.conversation import Conversation
from ...models.message import Message
from .constants import MAX_OPENED_MESSAGES


class ConversationNotFound(LookupError):
    pass


# One row of the conversation list.
@dataclass
class ConversationListItem:
    id: UUID
    title: str
    updated_at: datetime
    message_count: int


def _title(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= 60 else text[:57] + "…"


async def create(
    session: AsyncSession, user_id: UUID, first_message: str
) -> Conversation:
    """A new, empty conversation titled from its first message."""
    stmt = (
        insert(Conversation)
        .values(user_id=user_id, title=_title(first_message))
        .returning(Conversation)
    )
    return (await session.scalars(stmt)).one()


async def get(
    session: AsyncSession, user_id: UUID, conversation_id: UUID
) -> Conversation | None:
    """The user's conversation with its history and messages, or None."""
    stmt = (
        select(Conversation)
        .where(Conversation.id == conversation_id, Conversation.user_id == user_id)
        .options(
            selectinload(Conversation.messages).options(
                selectinload(Message.artifacts), selectinload(Message.memories)
            )
        )
    )
    return await session.scalar(stmt)


async def require(
    session: AsyncSession, user_id: UUID, conversation_id: UUID
) -> Conversation:
    """Like get, but raises ConversationNotFound."""
    conv = await get(session, user_id, conversation_id)
    if conv is None:
        raise ConversationNotFound(conversation_id)
    return conv


async def messages_between(
    session: AsyncSession, user_id: UUID, conversation_id: UUID, first: int, last: int
) -> list[Message]:
    """The messages of the user's conversation at these positions, both included."""
    return list(
        await session.scalars(
            select(Message)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(
                Message.conversation_id == conversation_id,
                Conversation.user_id == user_id,
                Message.position.between(first, last),
            )
            .order_by(Message.position)
            .limit(MAX_OPENED_MESSAGES)
        )
    )


async def list_for_user(
    session: AsyncSession, user_id: UUID
) -> list[ConversationListItem]:
    """The user's conversations, most recently updated first."""
    stmt = (
        select(
            Conversation.id,
            Conversation.title,
            Conversation.updated_at,
            func.count(Message.id),
        )
        .outerjoin(Message, Message.conversation_id == Conversation.id)
        .where(Conversation.user_id == user_id)
        .group_by(Conversation.id)
        .order_by(Conversation.updated_at.desc())
    )
    rows = await session.execute(stmt)
    return [
        ConversationListItem(
            id=id, title=title, updated_at=updated_at, message_count=count
        )
        for id, title, updated_at, count in rows
    ]


async def delete(session: AsyncSession, user_id: UUID, conversation_id: UUID) -> bool:
    """Delete the user's conversation (its messages go with it); False if there was none."""
    stmt = (
        sql_delete(Conversation)
        .where(Conversation.id == conversation_id, Conversation.user_id == user_id)
        .returning(Conversation.id)
    )
    return await session.scalar(stmt) is not None


async def record_turn(
    session: AsyncSession,
    user_id: UUID,
    conversation_id: UUID,
    user: str,
    reply: str,
    history: list[ModelMessage],
    model: str,
    files: Sequence[Artifact] = (),
) -> UUID:
    """Save one completed turn: the new history, the two displayed messages and the user's files.
    Returns the id of the reply.

    Raises ConversationNotFound if the conversation was deleted while the reply streamed.
    """
    # The update locks the conversation row first, so two turns finishing at once on the same
    # conversation get consecutive positions instead of a unique violation.
    updated = await session.scalar(
        update(Conversation)
        .where(Conversation.id == conversation_id, Conversation.user_id == user_id)
        .values(model_history=history, updated_at=func.now())
        .returning(Conversation.id)
    )
    if updated is None:
        raise ConversationNotFound(conversation_id)
    position = await session.scalar(
        select(func.coalesce(func.max(Message.position) + 1, 0)).where(
            Message.conversation_id == conversation_id
        )
    )
    assert position is not None  # an aggregate always returns one row
    question = Message(
        conversation_id=conversation_id, position=position, role="user", content=user
    )
    answer = Message(
        conversation_id=conversation_id,
        position=position + 1,
        role="assistant",
        content=reply,
        model=model,
    )
    session.add_all([question, answer])
    await session.flush()
    session.add_all(
        MessageArtifact(message_id=question.id, artifact_id=f.id) for f in files
    )
    await session.flush()
    return answer.id
