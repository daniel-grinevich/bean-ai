"""Tool results that were too long for the prompt, always scoped to one user's chat."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...models.conversation import Conversation
from ...models.thread import ToolResult
from .conversations import ConversationNotFound


async def save(
    session: AsyncSession, user_id: UUID, conversation_id: UUID, tool: str, text: str
) -> int:
    """Save a result; returns its number in the chat. Raises ConversationNotFound."""
    # The lock gives results that are saved at the same time different numbers.
    mine = await session.scalar(
        select(Conversation.id)
        .where(Conversation.id == conversation_id, Conversation.user_id == user_id)
        .with_for_update()
    )
    if mine is None:
        raise ConversationNotFound(conversation_id)
    last = await session.scalar(
        select(func.max(ToolResult.number)).where(
            ToolResult.conversation_id == conversation_id
        )
    )
    # Postgres can't store these two.
    content = text.replace("\x00", "").encode("utf-8", "replace").decode()
    result = ToolResult(
        conversation_id=conversation_id,
        number=(last or 0) + 1,
        tool=tool,
        content=content,
        size=len(content),
    )
    session.add(result)
    await session.flush()
    return result.number


async def get(
    session: AsyncSession, user_id: UUID, conversation_id: UUID, number: int
) -> ToolResult | None:
    """A saved result of the user's chat, or None."""
    return await session.scalar(
        select(ToolResult)
        .join(Conversation, Conversation.id == ToolResult.conversation_id)
        .where(
            ToolResult.conversation_id == conversation_id,
            ToolResult.number == number,
            Conversation.user_id == user_id,
        )
    )
