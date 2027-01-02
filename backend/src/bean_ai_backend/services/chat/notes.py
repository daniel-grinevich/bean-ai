"""Bean's note on a chat, always scoped to one user's chat."""

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ...models.conversation import Conversation
from ...models.thread import ChatNote
from .conversations import ConversationNotFound


async def replace(
    session: AsyncSession, user_id: UUID, conversation_id: UUID, content: str
) -> None:
    """Write the chat's note over the old one; an empty one removes it. Raises ConversationNotFound."""
    mine = await session.scalar(
        select(Conversation.id).where(
            Conversation.id == conversation_id, Conversation.user_id == user_id
        )
    )
    if mine is None:
        raise ConversationNotFound(conversation_id)
    if not content:
        await session.execute(
            delete(ChatNote).where(ChatNote.conversation_id == conversation_id)
        )
        return
    await session.execute(
        insert(ChatNote)
        .values(conversation_id=conversation_id, content=content)
        .on_conflict_do_update(
            index_elements=["conversation_id"],
            set_={"content": content, "updated_at": func.now()},
        )
    )
