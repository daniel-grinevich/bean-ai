from uuid import UUID

from fastapi import APIRouter, HTTPException, Response

from ..core.auth import CurrentUserDep
from ..core.database import SessionsDep
from ..schemas.attachments import Attachment
from ..schemas.conversations import ChatMessage, ConversationDetail, ConversationSummary
from ..services.chat import conversations as service
from ..services.chat.conversations import ConversationNotFound

router = APIRouter()


@router.get("/conversations")
async def list_conversations(
    user: CurrentUserDep, sessions: SessionsDep
) -> list[ConversationSummary]:
    async with sessions.begin() as session:
        items = await service.list_for_user(session, user.id)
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
    conversation_id: UUID, user: CurrentUserDep, sessions: SessionsDep
) -> ConversationDetail:
    async with sessions.begin() as session:
        try:
            c = await service.require(session, user.id, conversation_id)
        except ConversationNotFound:
            raise HTTPException(
                status_code=404, detail="Conversation not found"
            ) from None
    messages = [
        ChatMessage(
            role=m.role,
            content=m.content,
            model=m.model,
            attachments=[Attachment.model_validate(a) for a in m.artifacts],
        )
        for m in c.messages
    ]
    return ConversationDetail(
        id=c.id, title=c.title, updated_at=c.updated_at, messages=messages
    )


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: UUID, user: CurrentUserDep, sessions: SessionsDep
) -> Response:
    async with sessions.begin() as session:
        deleted = await service.delete(session, user.id, conversation_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return Response(status_code=204)
