"""Keeps a chat within what its model can read: long tool results, the note, and older messages.

Every tool call of every agent goes through Thread.wrap_tool_execute, also those of plugins. Pydantic
AI has the hooks for this. Its harness has ready-made versions, but they keep results in files without
an owner and rewrite the history, and bean needs both tied to one user's chat in its database.
"""

import asyncio
import json
import logging
from dataclasses import dataclass, replace

from pydantic_ai import FunctionToolset, RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.capabilities.abstract import WrapToolExecuteHandler
from pydantic_ai.messages import (
    ModelResponse,
    ToolCallPart,
    ToolReturn,
    ToolReturnPart,
)
from pydantic_ai.models import ModelRequestContext
from pydantic_ai.tools import ToolDefinition

from ...services.artifacts.text import count_lines, read_lines, search_lines
from ...services.chat import conversations, notes, results
from ...services.chat.constants import (
    LABEL_TOKENS,
    MAX_NOTE_CHARS,
    MAX_SAVED_CHARS,
    MIN_OPEN_CHARS,
    RESULT_PREVIEW_CHARS,
    RESULT_SLACK_CHARS,
)
from ...services.chat.tokens import overhead_tokens, remember_estimate, text_tokens
from ..deps import AgentDeps
from .constants import REFETCHABLE

logger = logging.getLogger(__name__)

thread_tools: FunctionToolset[AgentDeps] = FunctionToolset()

NO_ROOM = (
    "You have opened as much as fits in one turn. Answer with what you have, keep what matters with "
    "update_note, and tell the user if something is missing."
)
NO_CHAT = "There is no chat to look in."


@thread_tools.tool(metadata=REFETCHABLE)
async def open_result(
    ctx: RunContext[AgentDeps], number: int, start_line: int = 1, find: str = ""
) -> str:
    """Open a tool result of this chat that was too long to show. Returns numbered lines. Use `find`
    first if you know what you are looking for.

    Args:
        number: The number of the result, like 12 for "Result 12".
        start_line: The first line to read.
        find: A word or phrase. Returns only the lines that contain it, ignoring case.
    """
    deps = ctx.deps
    if deps.conversation_id is None:
        return NO_CHAT
    async with deps.sessions.begin() as session:
        result = await results.get(session, deps.user.id, deps.conversation_id, number)
    if result is None:
        return f"There is no result {number} in this chat."
    if find:
        text = await asyncio.to_thread(search_lines, result.content, find)
        return _opened(deps, text)
    limit = _left_to_open(deps)
    if limit < MIN_OPEN_CHARS:
        return NO_ROOM
    return _opened(
        deps, await asyncio.to_thread(read_lines, result.content, start_line, limit)
    )


@thread_tools.tool(metadata=REFETCHABLE)
async def open_messages(
    ctx: RunContext[AgentDeps], first: int, last: int, skip: int = 0
) -> str:
    """Read older messages of this chat as they were written, when a summary isn't enough.

    Args:
        first: The first message, like 40 for "Messages 40–60".
        last: The last message.
        skip: How many characters of the first message to skip, to go on in a long one.
    """
    deps = ctx.deps
    if deps.conversation_id is None:
        return NO_CHAT
    limit = _left_to_open(deps)
    if limit < MIN_OPEN_CHARS:
        return NO_ROOM
    async with deps.sessions.begin() as session:
        messages = await conversations.messages_between(
            session, deps.user.id, deps.conversation_id, first, last
        )
    if not messages:
        return f"This chat has no messages {first} to {last}."
    shown: list[str] = []
    for message in messages:
        start = max(skip, 0) if message.position == first else 0
        who = "the user" if message.role == "user" else "you"
        text = f"Message {message.position}, {who}: {message.content[start:]}"
        room = limit - sum(len(s) + 2 for s in shown)
        if len(text) <= room:
            shown.append(text)
            continue
        if shown:
            shown.append(f"(Go on with first={message.position}.)")
        else:
            shown.append(text[:room])
            read = start + room - (len(text) - len(message.content[start:]))
            shown.append(f"(Go on with first={message.position}, skip={read}.)")
        break
    return _opened(deps, "\n\n".join(shown))


@thread_tools.tool
async def update_note(ctx: RunContext[AgentDeps], note: str) -> str:
    """Replace your note on this chat. You see it in every later turn, also when the messages it is
    about are summarized. Use it in longer tasks: when something is decided, and after you read a long
    result. Include what is still true from the old note.

    Args:
        note: At most 2,000 characters: the goal, decisions, open questions, and what you learned from
            results, with their numbers.
    """
    deps = ctx.deps
    if deps.conversation_id is None:
        return NO_CHAT
    note = note.replace("\x00", "").strip()
    if len(note) > MAX_NOTE_CHARS:
        return (
            f"Not saved: it has {len(note)} characters and the limit is {MAX_NOTE_CHARS}. "
            "Write a shorter one."
        )
    async with deps.sessions.begin() as session:
        await notes.replace(session, deps.user.id, deps.conversation_id, note)
    return "Saved."


def _left_to_open(deps: AgentDeps) -> int:
    budget = deps.thread.budget
    return min(budget.result_chars, budget.open_chars - deps.thread.opened)


def _opened(deps: AgentDeps, text: str) -> str:
    """Count what is shown. Two calls at the same time can both get here, so check again."""
    limit = _left_to_open(deps) + RESULT_SLACK_CHARS
    if limit < MIN_OPEN_CHARS:
        return NO_ROOM
    text = text[:limit]
    deps.thread.opened += len(text)
    return text


def _call_key(call: ToolCallPart, args: dict[str, object]) -> str:
    return f"{call.tool_name} {json.dumps(args, sort_keys=True, default=str)}"


def _as_text(call: ToolCallPart, result: object) -> str | None:
    """What the model would read; None if there is a picture or another file in it."""
    part = ToolReturnPart(call.tool_name, result, call.tool_call_id)
    return None if part.files else part.model_response_str()


@dataclass
class ChatThread(AbstractCapability[AgentDeps]):
    """Keeps long chats and long tool results within the model's context. Every agent has it."""

    def get_toolset(self) -> FunctionToolset[AgentDeps]:
        return thread_tools

    async def before_model_request(
        self, ctx: RunContext[AgentDeps], request_context: ModelRequestContext
    ) -> ModelRequestContext:
        # Only changes this request: what is saved keeps every message.
        overhead = overhead_tokens(request_context.model_request_parameters)
        messages = ctx.deps.thread.fit(request_context.messages, overhead)
        return replace(request_context, messages=messages)

    async def after_model_request(
        self,
        ctx: RunContext[AgentDeps],
        *,
        request_context: ModelRequestContext,
        response: ModelResponse,
    ) -> ModelResponse:
        # Saved with the reply, so the next turn knows how good the estimate was.
        thread = ctx.deps.thread
        remember_estimate(
            response,
            int(thread.request_tokens / thread.correction),
            overhead_tokens(request_context.model_request_parameters),
        )
        return response

    async def wrap_tool_execute(
        self,
        ctx: RunContext[AgentDeps],
        *,
        call: ToolCallPart,
        tool_def: ToolDefinition,
        args: dict[str, object],
        handler: WrapToolExecuteHandler,
    ) -> object:
        calls = ctx.deps.thread.calls
        about = tool_def.metadata or {}
        key = _call_key(call, args)
        if key in calls and not about.get("repeatable"):
            number = calls[key]
            where = f"see result {number}" if number else "it is above"
            return (
                f"You already have this: you made the same call in this turn, {where}."
            )
        calls[key] = None
        try:
            result = await handler(args)
            return await self._fit(
                ctx, call, key, result, bool(about.get("refetchable"))
            )
        except BaseException:
            # It has no answer, so it may be tried again.
            calls.pop(key, None)
            raise

    async def _fit(
        self,
        ctx: RunContext[AgentDeps],
        call: ToolCallPart,
        key: str,
        result: object,
        refetchable: bool,
    ) -> object:
        """The result as the model gets it: as it is, or the start of it if it is too long."""
        thread = ctx.deps.thread
        value = result.return_value if isinstance(result, ToolReturn) else result
        text = _as_text(call, value)
        if text is None:
            return result
        answer = ctx.messages[-1] if ctx.messages else None
        room = thread.room_for_results(
            answer if isinstance(answer, ModelResponse) else None
        )
        tokens = int(text_tokens(text) * thread.correction)
        limit = thread.budget.result_chars + (RESULT_SLACK_CHARS if refetchable else 0)
        if tokens > room:
            limit = min(limit, len(text) * max(room, 0) // tokens)
        if len(text) <= limit:
            thread.result_tokens += tokens
            return result
        if refetchable:
            shown = (
                f"{text[:limit]}\n[Cut here: there is no room for more in this turn.]"
            )
        else:
            # Results of calls made together are saved at the same time. Each takes its room before it
            # waits for the database, or they would all count on the same room.
            start = text[: min(limit, RESULT_PREVIEW_CHARS)]
            reserved = int((text_tokens(start) + LABEL_TOKENS) * thread.correction)
            thread.result_tokens += reserved
            shown = await self._save(ctx, call, key, text, start)
            thread.result_tokens -= reserved
        thread.result_tokens += int(text_tokens(shown) * thread.correction)
        if isinstance(result, ToolReturn):
            return replace(result, return_value=shown)
        return shown

    async def _save(
        self,
        ctx: RunContext[AgentDeps],
        call: ToolCallPart,
        key: str,
        text: str,
        start: str,
    ) -> str:
        deps = ctx.deps
        size = f"{len(text):,} characters"
        try:
            if deps.conversation_id is None:
                raise conversations.ConversationNotFound
            async with deps.sessions.begin() as session:
                number = await results.save(
                    session,
                    deps.user.id,
                    deps.conversation_id,
                    call.tool_name,
                    text[:MAX_SAVED_CHARS],
                )
        except Exception:
            # Fails open: the turn goes on with the start of the result, and the model knows.
            logger.exception("saving a result of %s failed", call.tool_name)
            deps.thread.calls.pop(key, None)
            return (
                f"[This result has {size}, too long to show, and saving it failed. Only the start is "
                f"here. Tell the user if you need the rest.]\n{start}"
            )
        deps.thread.calls[key] = number
        lines = await asyncio.to_thread(count_lines, text[:MAX_SAVED_CHARS])
        lost = (
            f" Only the first {MAX_SAVED_CHARS:,} were saved."
            if len(text) > MAX_SAVED_CHARS
            else ""
        )
        # services/chat/summaries.py finds the number by how both of these start.
        if not start:
            return (
                f"[Result {number} from {call.tool_name}: saved, but there is no room to show it. "
                "Don't look up more in this turn: answer with what you have.]"
            )
        return (
            f"[Result {number} from {call.tool_name}: {size}, {lines:,} lines.{lost} Only the start is "
            f"shown. open_result(number={number}) reads it in parts or finds a word in it. Keep what you "
            f"learn from it with update_note.]\n{start}"
        )
