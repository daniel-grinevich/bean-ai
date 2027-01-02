"""Merges a user's facts that say the same thing, and replaces outdated ones.

Facts are personal and some come from private chats, so only the local model sees them. If it isn't
running nothing happens: this never uses a cloud model, never switches the GPUs and never takes their
lock.
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic_ai.exceptions import AgentRunError
from pydantic_ai.models import Model
from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ...agents.factory import build_model
from ...agents.tidier import Merge, replaces, suggest_merges
from ...core.config import model_registry
from ...core.database import Sessions
from ...lib.vllm import VllmClient
from ...models.memories import (
    MemoryReplacement,
    PersonalMemory,
    ReplacedBecause,
    TidyMark,
)
from ..chat.local_models import gpus
from .constants import TIDY_TIMEOUT_SECONDS
from .memories import MemoryNotSaved, clean

logger = logging.getLogger(__name__)

Outcome = Literal[
    "merged",
    "nothing_to_merge",
    # Nothing was changed, and the next night tries again:
    "no_local_model",
    "no_answer",
    "bad_answer",
    "changed_meanwhile",
]
DONE: frozenset[Outcome] = frozenset({"merged", "nothing_to_merge"})


class BadAnswer(Exception):
    """The model suggested something that isn't allowed. The message has no text from the facts."""


class ChangedMeanwhile(Exception):
    """A fact is not what the model saw any more."""


@dataclass(frozen=True)
class Snapshot:
    """A fact as the model saw it."""

    id: UUID
    content: str
    created_at: datetime


@dataclass(frozen=True)
class CheckedMerge:
    old_ids: list[UUID]
    content: str
    reason: ReplacedBecause


# Facts with an end date are left out: "in Porto until Friday" must not replace "lives in Lisbon".
# So are facts that came back because the user undid a merge.
_TIDIED = (
    (PersonalMemory.status == "kept")
    & PersonalMemory.ends_on.is_(None)
    & ~exists().where(
        TidyMark.memory_id == PersonalMemory.id, TidyMark.mark == "left_alone"
    )
)


async def people_to_tidy(session: AsyncSession) -> list[UUID]:
    """Everyone with a fact that was never compared with their others."""
    unseen = ~exists().where(TidyMark.memory_id == PersonalMemory.id)
    people = (
        select(PersonalMemory.user_id)
        .where(_TIDIED, unseen)
        .distinct()
        .order_by(PersonalMemory.user_id)
    )
    return list(await session.scalars(people))


async def take_snapshot(session: AsyncSession, user_id: UUID) -> list[Snapshot]:
    facts = await session.scalars(
        select(PersonalMemory)
        .where(PersonalMemory.user_id == user_id, _TIDIED)
        .order_by(PersonalMemory.created_at, PersonalMemory.id)
    )
    return [Snapshot(f.id, f.content, f.created_at) for f in facts]


def check(merges: list[Merge], seen: list[Snapshot]) -> list[CheckedMerge]:
    """Raises BadAnswer if anything is wrong with any of them: a model that gets one wrong isn't
    trusted with the others."""
    used: set[int] = set()
    checked: list[CheckedMerge] = []
    for merge in merges:
        numbers = set(merge.numbers)
        if len(numbers) < 2:
            raise BadAnswer("a merge of fewer than two facts")
        if not numbers <= set(range(1, len(seen) + 1)):
            raise BadAnswer("a fact that isn't in the list")
        if numbers & used:
            raise BadAnswer("a fact in two merges")
        used |= numbers
        old = [seen[n - 1] for n in sorted(numbers)]
        try:
            content = clean(merge.fact)
        except MemoryNotSaved as e:
            raise BadAnswer(f"refused text: {type(e).__name__}") from None
        # Something that isn't in the facts was added, and memory must not grow by tidying.
        if len(content) > sum(len(f.content) for f in old):
            raise BadAnswer("text longer than the facts it replaces")
        checked.append(CheckedMerge([f.id for f in old], content, merge.reason))
    return checked


async def apply(
    session: AsyncSession,
    user_id: UUID,
    seen: list[Snapshot],
    merges: list[CheckedMerge],
) -> None:
    """Make the merges and mark every seen fact as checked. Raises ChangedMeanwhile or BadAnswer;
    roll back then, so it's all or nothing."""
    # Locked, so that nobody can forget or change one until this is saved.
    rows = await session.scalars(
        select(PersonalMemory)
        .where(
            PersonalMemory.id.in_([f.id for f in seen]),
            PersonalMemory.user_id == user_id,
            _TIDIED,
        )
        .order_by(PersonalMemory.id)
        .with_for_update(of=PersonalMemory)
        .execution_options(populate_existing=True)
    )
    now = {row.id: row for row in rows}
    if {(id, r.content) for id, r in now.items()} != {(f.id, f.content) for f in seen}:
        raise ChangedMeanwhile
    replaced: set[UUID] = set()
    for merge in merges:
        for id in merge.old_ids:
            now[id].status = "replaced"
        replaced.update(merge.old_ids)
    await session.flush()
    new_ids: list[UUID] = []
    for merge in merges:
        new_id = await session.scalar(
            insert(PersonalMemory)
            .values(user_id=user_id, content=merge.content)
            .on_conflict_do_nothing()
            .returning(PersonalMemory.id)
        )
        if new_id is None:
            # Maybe one the user took back, which must not return through a merge.
            raise BadAnswer("text that is already another fact")
        new_ids.append(new_id)
        await session.execute(
            insert(MemoryReplacement).values(
                [
                    {"old_id": old, "new_id": new_id, "reason": merge.reason}
                    for old in merge.old_ids
                ]
            )
        )
    checked = [*(now.keys() - replaced), *new_ids]
    await session.execute(
        insert(TidyMark)
        .values([{"memory_id": id, "mark": "checked"} for id in checked])
        .on_conflict_do_nothing()
    )


async def _local_model(vllm: VllmClient | None) -> Model | None:
    """The model the GPUs run right now, whichever it is."""
    if vllm is None:
        logger.warning("Tidying is skipped: VLLM_URL is not set")
        return None
    now = await gpus(vllm)
    entry = model_registry.get(now.running) if now.running else None
    # Fails closed: anything but our own server would be a cloud model.
    if entry is None or entry.provider != "vllm":
        logger.warning(
            "Tidying is skipped: no local model is running%s",
            f", the GPUs are loading {now.loading}" if now.loading else "",
        )
        return None
    return build_model(entry)


async def _loses_nothing(
    model: Model, seen: list[Snapshot], merge: CheckedMerge
) -> bool:
    """Ask again, about each fact apart."""
    old = [f.content for f in seen if f.id in merge.old_ids]
    return all([await replaces(model, text, merge.content) for text in old])


async def tidy(sessions: Sessions, vllm: VllmClient | None, user_id: UUID) -> Outcome:
    """Tidy one person's facts.

    Fails closed: unless the model answers and every check passes, nothing changes. Database errors
    are raised, for the job to try again.
    """
    async with sessions.begin() as session:
        seen = await take_snapshot(session, user_id)
    if not seen:
        return "nothing_to_merge"
    merges: list[CheckedMerge] = []
    try:
        if len(seen) > 1:
            model = await _local_model(vllm)
            if model is None:
                return "no_local_model"
            async with asyncio.timeout(TIDY_TIMEOUT_SECONDS):
                suggested = await suggest_merges(
                    model, [(f.created_at.date(), f.content) for f in seen]
                )
                checked = check(suggested, seen)
                merges = [m for m in checked if await _loses_nothing(model, seen, m)]
            if len(merges) < len(checked):
                logger.info(
                    "Tidying left out %s of %s merges for user %s: a fact would be lost",
                    len(checked) - len(merges),
                    len(checked),
                    user_id,
                )
        async with sessions.begin() as session:
            await apply(session, user_id, seen, merges)
    # Only the kind of error: a model's error can quote the facts.
    except (AgentRunError, TimeoutError) as e:
        logger.warning(
            "Tidying is skipped for user %s: the local model gave no usable answer (%s)",
            user_id,
            type(e).__name__,
        )
        return "no_answer"
    except BadAnswer as e:
        logger.warning("Tidying changed nothing for user %s: %s", user_id, e)
        return "bad_answer"
    except ChangedMeanwhile:
        logger.warning(
            "Tidying changed nothing for user %s: a fact changed meanwhile", user_id
        )
        return "changed_meanwhile"
    logger.info("Tidied the facts of user %s: %s merges", user_id, len(merges))
    return "merged" if merges else "nothing_to_merge"
