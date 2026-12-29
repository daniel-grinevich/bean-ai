import logging
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

from pydantic_ai.exceptions import ModelHTTPError
from sqlalchemy.ext.asyncio import AsyncSession

from ...agents.deps import AgentDeps
from ...agents.errors import AgentUnavailable
from ...agents.factory import get_agent
from ...core.config import model_registry
from ...models.conversation import Conversation
from ...models.user import User
from . import conversations as conversation_service
from .model_lock import forget_model

logger = logging.getLogger("bean")

# One streamed event: its name (start, delta, done or error) and its JSON payload.
Event = tuple[str, dict[str, Any]]


async def open_conversation(
    session: AsyncSession, user: User, conversation_id: UUID | None, message: str
) -> Conversation:
    """The user's conversation to continue, or a new one titled from the first message. Raises ConversationNotFound."""
    if conversation_id is not None:
        return await conversation_service.require(session, user.id, conversation_id)
    return await conversation_service.create(session, user.id, message)


# Runs one turn: start → delta… → done, or error.
# Holds no database session while the reply streams: it takes one only to save the turn.
async def run_turn(
    deps: AgentDeps,
    conv: Conversation,
    message: str,
    agent_id: str,
    model_id: str,
) -> AsyncIterator[Event]:
    yield "start", {"conversation_id": str(conv.id), "model": model_id}
    try:
        agent = get_agent(agent_id, model_id)
        reply = ""
        async with agent.run_stream(
            message, message_history=conv.model_history, deps=deps
        ) as result:
            async for delta in result.stream_text(delta=True, debounce_by=None):
                reply += delta
                yield "delta", {"text": delta}
        history = result.all_messages()
    except AgentUnavailable as e:
        yield "error", {"message": str(e)}
        return
    except Exception as e:
        logger.exception("chat run failed (conversation %s)", conv.id)
        entry = model_registry.get(model_id)
        if (
            entry is not None
            and entry.provider == "vllm"
            and isinstance(e, ModelHTTPError)
            and e.status_code == 404
        ):
            # vLLM restarted with another model, so the gpu_lock row is wrong.
            await forget_model(deps.sessions, model_id)
            yield (
                "error",
                {"message": f"{entry.label} isn't running right now. Try again."},
            )
            return
        yield (
            "error",
            {
                "message": "The model request failed. Check the server logs and try again."
            },
        )
        return
    # Only completed turns are saved; if the client stops mid-reply, nothing is recorded.
    # A failed save is an error event, never a `done`: the reply was shown but isn't stored.
    try:
        async with deps.sessions.begin() as session:
            await conversation_service.record_turn(
                session, deps.user.id, conv.id, message, reply, history, model_id
            )
    except Exception:
        logger.exception("saving the turn failed (conversation %s)", conv.id)
        yield (
            "error",
            {
                "message": "The reply couldn't be saved, so it won't be in this conversation. "
                "Check the server logs and try again."
            },
        )
        return
    yield "done", {}
