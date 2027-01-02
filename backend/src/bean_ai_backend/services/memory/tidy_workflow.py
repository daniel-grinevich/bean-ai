"""Every night: tidy the facts of each person whose facts changed."""

from collections import Counter
from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError

with workflow.unsafe.imports_passed_through():
    from .constants import TIDY_TIMEOUT_SECONDS
    from .tidy_activities import TidyActivities
    from .tidying import DONE

RETRY = RetryPolicy(maximum_attempts=3)


@workflow.defn
class TidyMemories:
    @workflow.run
    async def run(self) -> dict[str, int]:
        """How many people had which outcome.

        If anyone was skipped or failed, the run ends as failed with these numbers, so it can't look
        like a success. Everyone else is done by then, and the next night tries the rest again.
        """
        people = await workflow.execute_activity_method(
            TidyActivities.people_to_tidy,
            start_to_close_timeout=timedelta(minutes=1),
            retry_policy=RETRY,
        )
        outcomes: Counter[str] = Counter()
        # One at a time: the GPUs are shared with people who are chatting.
        for user_id in people:
            try:
                outcome = await workflow.execute_activity_method(
                    TidyActivities.tidy_person,
                    user_id,
                    start_to_close_timeout=timedelta(seconds=TIDY_TIMEOUT_SECONDS + 60),
                    retry_policy=RETRY,
                )
            except ActivityError:
                outcome = "failed"
            outcomes[outcome] += 1
        if outcomes.keys() - DONE:
            counts = ", ".join(f"{name}: {n}" for name, n in sorted(outcomes.items()))
            raise ApplicationError(
                f"Not everyone's facts were tidied. {counts}",
                type="NotAllTidied",
                non_retryable=True,
            )
        return dict(outcomes)
