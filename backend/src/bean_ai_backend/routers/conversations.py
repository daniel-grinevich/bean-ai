from dataclasses import asdict
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response

from ..db.pool import PoolDep
from ..identity import CurrentUserDep
from ..schemas.conversations import ChatMessage, ConversationDetail, ConversationSummary
from ..services import store
from ..services.store import ConversationNotFound

router = APIRouter()


@router.get("/conversations")
async def list_conversations(
    user: CurrentUserDep, pool: PoolDep
) -> list[ConversationSummary]:
    async with pool.connection() as conn:
        items = await store.list_for_user(conn, user.id)
    return [
        ConversationSummary(
            id=c.id,
            title=c.title,
            updated_at=c.updated_at,
            message_count=c.message_count,
        )
        for c in items
    ]


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: UUID, user: CurrentUserDep, pool: PoolDep
) -> ConversationDetail:
    async with pool.connection() as conn:
        try:
            c = await store.require(conn, user.id, conversation_id)
        except ConversationNotFound:
            raise HTTPException(
                status_code=404, detail="Conversation not found"
            ) from None
    messages = [ChatMessage(**asdict(m)) for m in c.messages]
    return ConversationDetail(
        id=c.id, title=c.title, updated_at=c.updated_at, messages=messages
    )


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: UUID, user: CurrentUserDep, pool: PoolDep
) -> Response:
    async with pool.connection() as conn:
        deleted = await store.delete(conn, user.id, conversation_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return Response(status_code=204)
