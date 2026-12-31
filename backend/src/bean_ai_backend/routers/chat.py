from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from ..agents.deps import AgentDepsDep
from ..core.config import agents, model_registry
from ..core.connections import ConnectionsDep
from ..models.artifact import Artifact
from ..schemas.chat import ChatRequest
from ..schemas.chat_events import ChatEvent
from ..services.artifacts import files as artifact_service
from ..services.artifacts.files import ArtifactNotFound
from ..services.chat.conversations import ConversationNotFound
from ..services.chat.files import unreadable
from ..services.chat.model_lock import ModelInUse, ModelUnavailable, get_or_lock_model
from ..services.chat.turns import open_conversation, run_turn

router = APIRouter()


def sse(event: ChatEvent) -> str:
    """Format one server-sent event: `event: <name>` plus a JSON `data:` line."""
    return f"event: {event.name}\ndata: {event.model_dump_json()}\n\n"


def _check_readable(files: list[Artifact], model_id: str) -> None:
    entry = model_registry.get(model_id)
    if entry is None:
        return
    if bad := unreadable(files, entry.provider):
        names = ", ".join(f.filename for f in bad)
        raise HTTPException(
            status_code=422,
            detail=f"{entry.label} can only read text files, so it can't open {names}.",
        )


@router.post("/chat")
async def chat(
    req: ChatRequest, deps: AgentDepsDep, connections: ConnectionsDep
) -> StreamingResponse:
    # We check if the model request is the current one used.
    try:
        model = await get_or_lock_model(
            deps.sessions, connections.vllm, deps.user.id, req.model
        )
    except ModelInUse as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    except ModelUnavailable as e:
        raise HTTPException(status_code=503, detail=str(e)) from None

    async with deps.sessions.begin() as session:
        # If files were attached with request, we must bring them into context
        # Find conversation
        try:
            files = await artifact_service.require(
                session, deps.user.id, req.attachment_ids
            )
            _check_readable(files, model)
            conv = await open_conversation(
                session, deps.user, req.conversation_id, req.message
            )
        except ConversationNotFound:
            raise HTTPException(
                status_code=404, detail="Conversation not found"
            ) from None
        except ArtifactNotFound:
            raise HTTPException(
                status_code=404, detail="Attached file not found"
            ) from None

    turn = run_turn(
        deps,
        conv,
        req.message,
        req.agent or agents.default,
        model,
        files,
    )
    return StreamingResponse(
        (sse(event) async for event in turn),
        media_type="text/event-stream",
        # Important to not cache anything or buffer b/c sometimes proxies auto do that for you.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
