"""Remembers what a message says about its user, without being asked to."""

import asyncio
import logging
from dataclasses import dataclass, field
from uuid import UUID

from pydantic_ai.models import Model

from ...agents.learner import find_facts
from ...agents.llms import Provider
from ...core.clock import today
from ...core.database import Sessions
from ...schemas.memories import MemoryNote
from . import memories as service
from .constants import LEARN_TIMEOUT_SECONDS

logger = logging.getLogger("bean")

MEMORY_FULL = (
    "Bean's memory about you is full, so it didn't save everything. "
    "Make room in Memory, in the account menu."
)
NOT_SAVED = "Bean noticed something about you but couldn't save it."


@dataclass
class Learned:
    saved: list[MemoryNote] = field(default_factory=list)
    # Shown to the user, when something worth remembering may have been missed.
    problem: str | None = None


async def learn(
    sessions: Sessions,
    user_id: UUID,
    model: Model,
    provider: Provider,
    message: str,
    noted: list[UUID],
    reply_id: UUID,
) -> Learned:
    """Find the new facts in the user's message and show them under the reply, with the ones the
    agent noted itself. Uses the chat's own model, so a chat with a local model stays local.

    Fails open: the reply is already saved, so a problem here is logged and shown, never raised.
    """
    learned = Learned()
    ids = list(noted)
    try:
        async with sessions.begin() as session:
            known = await service.every_fact(session, user_id)
        async with asyncio.timeout(LEARN_TIMEOUT_SECONDS):
            facts = await find_facts(model, provider, message, known, today())
        for fact in facts:
            try:
                async with sessions.begin() as session:
                    if id := await service.write(
                        session, user_id, "user", fact.content, fact.ends_on
                    ):
                        ids.append(id)
            except service.MemoryIsSecret:
                # Without the fact: logs aren't a place for passwords either.
                logger.warning("a secret was kept out of memory (user %s)", user_id)
            except service.MemoryFull as e:
                logger.warning("memory is full for user %s: %s", user_id, e)
                learned.problem = MEMORY_FULL
            except service.MemoryNotSaved as e:
                logger.warning(
                    "memory not saved for user %s: %s %s", user_id, type(e).__name__, e
                )
                learned.problem = NOT_SAVED
    except Exception:
        logger.exception("learning from a message failed (user %s)", user_id)
        learned.problem = "Bean couldn't check this message for things to remember."
    try:
        async with sessions.begin() as session:
            shown = await service.show_on(session, user_id, ids, reply_id)
            learned.saved = [MemoryNote.model_validate(m) for m in shown]
    except Exception:
        logger.exception("showing new memories failed (user %s)", user_id)
        learned.problem = "Bean noted something about you but couldn't show it here."
    return learned
