"""What the nightly job does outside its workflow. Only ids and outcomes go to Temporal and back,
never a fact."""

from dataclasses import dataclass
from uuid import UUID

from temporalio import activity

from ...core.database import Sessions
from ...lib.temporal import without_details
from ...lib.vllm import VllmClient
from . import tidying


@dataclass
class TidyActivities:
    sessions: Sessions
    vllm: VllmClient | None

    @activity.defn
    @without_details
    async def people_to_tidy(self) -> list[UUID]:
        async with self.sessions.begin() as session:
            return await tidying.people_to_tidy(session)

    @activity.defn
    @without_details
    async def tidy_person(self, user_id: UUID) -> tidying.Outcome:
        return await tidying.tidy(self.sessions, self.vllm, user_id)
