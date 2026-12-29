import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from ..agents.deps import AgentDepsDep
from ..core.config import agents
from ..core.connections import ConnectionsDep
from ..schemas.chat import ChatRequest
from ..services.chat.conversations import ConversationNotFound
from ..services.chat.model_lock import ModelInUse, ModelUnavailable, get_or_lock_model
from ..services.chat.turns import open_conversation, run_turn

router = APIRouter()


def sse(event: str, data: dict) -> str:
    """Format one server-sent event: `event: <name>` plus a JSON `data:` line."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


# Streams the reply as server-sent events (see services.chat.turns.run_turn for the sequence).
@router.post("/chat")
async def chat(
    req: ChatRequest, deps: AgentDepsDep, connections: ConnectionsDep
) -> StreamingResponse:
    # First, so a refused model doesn't leave an empty conversation behind.
    try:
        model = await get_or_lock_model(
            deps.sessions, connections.vllm, deps.user.id, req.model
        )
    except ModelInUse as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    except ModelUnavailable as e:
        raise HTTPException(status_code=503, detail=str(e)) from None

    async with deps.sessions.begin() as session:
        try:
            conv = await open_conversation(
                session, deps.user, req.conversation_id, req.message
            )
        except ConversationNotFound:
            raise HTTPException(
                status_code=404, detail="Conversation not found"
            ) from None

    turn = run_turn(
        deps,
        conv,
        req.message,
        req.agent or agents.default,
        model,
    )
    return StreamingResponse(
        (sse(event, data) async for event, data in turn),
        media_type="text/event-stream",
        # Stop proxies (nginx, etc.) from buffering the stream.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
