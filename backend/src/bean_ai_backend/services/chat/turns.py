import asyncio
import logging
from collections.abc import AsyncIterator
from uuid import UUID

from pydantic_ai import AgentRunResultEvent
from pydantic_ai.exceptions import ModelContextWindowExceededError, ModelHTTPError
from pydantic_ai.messages import (
    AgentStreamEvent,
    ModelMessage,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
)
from sqlalchemy.ext.asyncio import AsyncSession

from ...agents.deps import AgentDeps
from ...agents.errors import AgentUnavailable, PromptTooLong
from ...agents.factory import build_model, get_agent
from ...agents.llms import ModelEntry
from ...core.config import model_registry
from ...lib.storage import StorageError
from ...models.artifact import Artifact
from ...models.conversation import Conversation
from ...models.user import User
from ...schemas.chat_events import (
    ChatEvent,
    DeltaEvent,
    DoneEvent,
    ErrorEvent,
    MemoryEvent,
    StartEvent,
)
from ..access import access
from ..memory.learning import learn
from . import conversations as conversation_service
from . import thread as thread_service
from .budget import Budget
from .excerpts import Excerpt, find
from .files import with_bytes, with_files, without_bytes
from .model_lock import forget_model
from .summaries import summarize
from .thread import Thread
from .tokens import last_measured

logger = logging.getLogger(__name__)


async def open_conversation(
    session: AsyncSession, user: User, conversation_id: UUID | None, message: str
) -> Conversation:
    """The user's conversation to continue, or a new one titled from the first message. Raises ConversationNotFound."""
    if conversation_id is not None:
        return await conversation_service.require(session, user.id, conversation_id)
    return await conversation_service.create(session, user.id, message)


class ReplyText:
    """The reply as it streams in: the model's text, without its tool calls and thinking."""

    def __init__(self) -> None:
        self.text = ""
        # Whether the next text starts a part: before and after a tool call are separate parts.
        self._new_part = True

    def add(self, event: AgentStreamEvent) -> str:
        """Take in one event; returns the text it adds, if any."""
        if isinstance(event, PartStartEvent) and isinstance(event.part, TextPart):
            self._new_part = True
            new = event.part.content
        elif isinstance(event, PartDeltaEvent) and isinstance(
            event.delta, TextPartDelta
        ):
            new = event.delta.content_delta
        else:
            return ""
        if self._new_part:
            new = new.lstrip()
            if not new:
                return ""
            self._new_part = False
            if self.text:
                new = f"\n\n{new}"
        self.text += new
        return new


async def _open_thread(
    deps: AgentDeps, conv: Conversation, entry: ModelEntry, message: str
) -> Thread:
    """What the model sees of the chat so far. Fails closed: without it, the turn stops instead of
    answering as if the chat were new. Raises StorageError."""
    async with deps.sessions.begin() as session:
        memory = await thread_service.load(session, deps.user.id, conv.id)
    past = [
        turn
        # A new chat's messages aren't loaded, and it has none.
        for turn in thread_service.place(
            conv.model_history, conv.messages if conv.model_history else []
        )
        if turn.first > memory.covered
    ]
    for turn in past:
        turn.messages = await with_bytes(
            deps.sessions, deps.storage, conv.id, turn.messages, entry.provider
        )
    correction, _ = last_measured(conv.model_history)
    excerpts: list[Excerpt] = []
    if memory.summaries:
        older = [m for m in conv.messages if m.position <= memory.covered]
        # In a thread: a chat can be very long.
        excerpts = await asyncio.to_thread(find, older, message)
    return Thread(
        Budget.for_model(entry), memory, past, excerpts, correction=correction
    )


# Runs one turn: start → delta… → (memory) → done, or error.
# Holds no database session while the reply streams: it takes one only to save the turn.
async def run_turn(
    deps: AgentDeps,
    conv: Conversation,
    message: str,
    agent_id: str,
    model_id: str,
    files: list[Artifact],
) -> AsyncIterator[ChatEvent]:
    yield StartEvent(conversation_id=conv.id, model=model_id)
    deps.conversation_id = conv.id
    try:
        agent = get_agent(agent_id, model_id)
        entry = model_registry.get(model_id)
        assert entry is not None  # get_agent checked it
        # Fails closed: if this can't be worked out, the turn stops.
        async with deps.sessions.begin() as session:
            deps.allowed = await access.work_out(session, deps.user.id)
        # Fails closed: a file that can't be read stops the turn, so the model never answers without it.
        prompt = await with_files(message, files, deps.storage, entry.provider)
        deps.thread = await _open_thread(deps, conv, entry, message)
        reply = ReplyText()
        history: list[ModelMessage] = []
        # Not run_stream: it takes the first text as the final answer, so a model that says
        # something before it calls a tool would stop there.
        async with agent.run_stream_events(
            prompt, message_history=deps.thread.history(), deps=deps
        ) as events:
            async for event in events:
                if isinstance(event, AgentRunResultEvent):
                    # Added to all that was there, not to the part that the model saw.
                    history = [
                        *conv.model_history,
                        *without_bytes(event.result.new_messages()),
                    ]
                    continue
                if new := reply.add(event):
                    yield DeltaEvent(text=new)
    except (PromptTooLong, ModelContextWindowExceededError):
        # The second is the provider's own count, when our estimate was too low.
        logger.warning("the prompt doesn't fit in %s", model_id)
        entry = model_registry.get(model_id)
        yield ErrorEvent(
            message=f"This is too long for {entry.label if entry else model_id}. Send a shorter "
            "message or fewer files, ask for less at once, or pick a model that can read more."
        )
        return
    except AgentUnavailable as e:
        yield ErrorEvent(message=str(e))
        return
    except StorageError:
        logger.exception("reading files failed (conversation %s)", conv.id)
        yield ErrorEvent(
            message="Bean couldn't open the attached files. Try again in a moment."
        )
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
            yield ErrorEvent(
                message=f"{entry.label} isn't running right now. Try again."
            )
            return
        yield ErrorEvent(
            message="The model request failed. Check the server logs and try again."
        )
        return
    if not reply.text:
        logger.error("empty reply from %s (conversation %s)", model_id, conv.id)
        yield ErrorEvent(message="The model gave an empty answer. Try again.")
        return
    # Only completed turns are saved; if the client stops mid-reply, nothing is recorded.
    # A failed save is an error event, never a `done`: the reply was shown but isn't stored.
    try:
        async with deps.sessions.begin() as session:
            reply_id = await conversation_service.record_turn(
                session,
                deps.user.id,
                conv.id,
                message,
                reply.text,
                history,
                model_id,
                files,
            )
    except Exception:
        logger.exception("saving the turn failed (conversation %s)", conv.id)
        yield ErrorEvent(
            message="The reply couldn't be saved, so it won't be in this conversation. "
            "Check the server logs and try again."
        )
        return
    # After the reply, so what bean noted itself with write_memory isn't noted twice.
    learned = await learn(
        deps.sessions,
        deps.user.id,
        build_model(entry),
        entry.provider,
        message,
        deps.noted,
        reply_id,
    )
    if learned.saved or learned.problem:
        yield MemoryEvent(saved=learned.saved, problem=learned.problem)
    await summarize(
        deps.sessions,
        deps.user.id,
        conv.id,
        build_model(entry),
        entry.provider,
        deps.thread.budget,
    )
    yield DoneEvent()
