"""Conversations and their messages in Postgres, always scoped to one user.

Plain functions over a connection; the caller owns the transaction (`async with
pool.connection() as conn:` commits when its block ends). Another user's conversation behaves
exactly like one that doesn't exist.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import class_row
from pydantic_ai.messages import ModelMessage, ModelMessagesTypeAdapter


class ConversationNotFound(LookupError):
    pass


# One displayed message. The API returns it as schemas.conversations.ChatMessage.
@dataclass
class Message:
    role: Literal["user", "assistant"]
    content: str
    # Which model id answered (assistant messages only).
    model: str | None = None


@dataclass
class Conversation:
    id: UUID
    title: str
    updated_at: datetime
    # What the agent needs to continue the conversation (includes tool calls, etc.).
    history: list[ModelMessage] = field(default_factory=list)
    # What the UI shows: just the user/assistant text.
    messages: list[Message] = field(default_factory=list)


# One row of the conversation list.
@dataclass
class ConversationListItem:
    id: UUID
    title: str
    updated_at: datetime
    message_count: int


def _title(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= 60 else text[:57] + "…"


async def create(
    conn: AsyncConnection, user_id: UUID, first_message: str
) -> Conversation:
    """A new, empty conversation titled from its first message."""
    cur = await conn.execute(
        "insert into conversations (user_id, title) values (%s, %s) returning id, title, updated_at",
        (user_id, _title(first_message)),
    )
    row = await cur.fetchone()
    assert row is not None  # insert … returning always returns the row
    return Conversation(id=row[0], title=row[1], updated_at=row[2])


async def get(
    conn: AsyncConnection, user_id: UUID, conversation_id: UUID
) -> Conversation | None:
    """The user's conversation with its history and messages, or None."""
    cur = await conn.execute(
        # ::text, so the history is parsed by Pydantic AI's own JSON adapter, not by psycopg.
        "select id, title, updated_at, model_history::text from conversations"
        " where id = %s and user_id = %s",
        (conversation_id, user_id),
    )
    row = await cur.fetchone()
    if row is None:
        return None
    async with conn.cursor(row_factory=class_row(Message)) as mcur:
        await mcur.execute(
            "select role, content, model from messages where conversation_id = %s order by position",
            (conversation_id,),
        )
        messages = await mcur.fetchall()
    return Conversation(
        id=row[0],
        title=row[1],
        updated_at=row[2],
        history=ModelMessagesTypeAdapter.validate_json(row[3]),
        messages=messages,
    )


async def require(
    conn: AsyncConnection, user_id: UUID, conversation_id: UUID
) -> Conversation:
    """Like get, but raises ConversationNotFound."""
    conv = await get(conn, user_id, conversation_id)
    if conv is None:
        raise ConversationNotFound(conversation_id)
    return conv


async def list_for_user(
    conn: AsyncConnection, user_id: UUID
) -> list[ConversationListItem]:
    """The user's conversations, most recently updated first."""
    async with conn.cursor(row_factory=class_row(ConversationListItem)) as cur:
        await cur.execute(
            """
            select c.id, c.title, c.updated_at, count(m.id)::int as message_count
            from conversations c left join messages m on m.conversation_id = c.id
            where c.user_id = %s
            group by c.id
            order by c.updated_at desc
            """,
            (user_id,),
        )
        return await cur.fetchall()


async def delete(conn: AsyncConnection, user_id: UUID, conversation_id: UUID) -> bool:
    """Delete the user's conversation (its messages go with it); False if there was none."""
    cur = await conn.execute(
        "delete from conversations where id = %s and user_id = %s",
        (conversation_id, user_id),
    )
    return cur.rowcount == 1


async def record_turn(
    conn: AsyncConnection,
    user_id: UUID,
    conversation_id: UUID,
    user: str,
    reply: str,
    history: list[ModelMessage],
    model: str,
) -> None:
    """Save one completed turn: the new history and the two displayed messages, atomically.

    Raises ConversationNotFound if the conversation was deleted while the reply streamed.
    """
    async with conn.transaction():
        # The update locks the conversation row first, so two turns finishing at once on the
        # same conversation get consecutive positions instead of a unique violation.
        cur = await conn.execute(
            "update conversations set model_history = %s::jsonb, updated_at = now()"
            " where id = %s and user_id = %s",
            (
                ModelMessagesTypeAdapter.dump_json(history).decode(),
                conversation_id,
                user_id,
            ),
        )
        if cur.rowcount != 1:
            raise ConversationNotFound(conversation_id)
        cur = await conn.execute(
            "select coalesce(max(position) + 1, 0) from messages where conversation_id = %s",
            (conversation_id,),
        )
        row = await cur.fetchone()
        assert row is not None  # an aggregate always returns one row
        position = row[0]
        async with conn.cursor() as ins:
            await ins.executemany(
                "insert into messages (conversation_id, position, role, content, model)"
                " values (%s, %s, %s, %s, %s)",
                [
                    (conversation_id, position, "user", user, None),
                    (conversation_id, position + 1, "assistant", reply, model),
                ],
            )
