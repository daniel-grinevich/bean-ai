import logging
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from ..agents.deps import AgentDeps
from ..agents.errors import AgentUnavailable
from ..agents.factory import get_agent
from ..conversations import service as store
from ..conversations.service import Conversation
from ..core.config import settings
from ..forgejo import open_clients
from ..users.service import User

logger = logging.getLogger("bean")

# One streamed event: its name (start, delta, done or error) and its JSON payload.
Event = tuple[str, dict[str, Any]]


async def open_conversation(
    conn: AsyncConnection, user: User, conversation_id: UUID | None, message: str
) -> Conversation:
    """The user's conversation to continue, or a new one titled from the first message. Raises ConversationNotFound."""
    if conversation_id is not None:
        return await store.require(conn, user.id, conversation_id)
    return await store.create(conn, user.id, message)


# Runs one turn: start → delta… → done, or error.
# Holds no database connection while the reply streams: it takes one only to save the turn.
async def run_turn(
    pool: AsyncConnectionPool,
    user: User,
    conv: Conversation,
    message: str,
    agent_id: str,
    model_id: str,
) -> AsyncIterator[Event]:
    yield "start", {"conversation_id": str(conv.id), "model": model_id}
    try:
        agent = get_agent(agent_id, model_id)
        reply = ""
        async with (
            open_clients(
                settings.forgejo_url,
                settings.forgejo_token,
                settings.forgejo_perms_token,
            ) as (forgejo, forgejo_perms),
            agent.run_stream(
                message,
                message_history=conv.history,
                deps=AgentDeps(
                    user=user,
                    db=pool,
                    repo=None,
                    forgejo=forgejo,
                    forgejo_perms=forgejo_perms,
                ),
            ) as result,
        ):
            async for delta in result.stream_text(delta=True, debounce_by=None):
                reply += delta
                yield "delta", {"text": delta}
        history = result.all_messages()
    except AgentUnavailable as e:
        yield "error", {"message": str(e)}
        return
    except Exception:
        logger.exception("chat run failed (conversation %s)", conv.id)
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
        async with pool.connection() as conn:
            await store.record_turn(
                conn, user.id, conv.id, message, reply, history, model_id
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
