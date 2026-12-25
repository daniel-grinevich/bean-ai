import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from ..core.auth import CurrentUserDep
from ..core.config import agents, model_registry
from ..core.database import SessionsDep
from ..schemas.chat import ChatRequest
from ..services.chat.conversations import ConversationNotFound
from ..services.chat.turns import open_conversation, run_turn

router = APIRouter()


def sse(event: str, data: dict) -> str:
    """Format one server-sent event: `event: <name>` plus a JSON `data:` line."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


# Streams the reply as server-sent events (see services.chat.turns.run_turn for the sequence).
@router.post("/chat")
async def chat(
    req: ChatRequest, user: CurrentUserDep, sessions: SessionsDep
) -> StreamingResponse:
    async with sessions.begin() as session:
        try:
            conv = await open_conversation(
                session, user, req.conversation_id, req.message
            )
        except ConversationNotFound:
            raise HTTPException(
                status_code=404, detail="Conversation not found"
            ) from None
    turn = run_turn(
        sessions,
        user,
        conv,
        req.message,
        req.agent or agents.default,
        req.model or model_registry.default,
    )
    return StreamingResponse(
        (sse(event, data) async for event, data in turn),
        media_type="text/event-stream",
        # Stop proxies (nginx, etc.) from buffering the stream.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
