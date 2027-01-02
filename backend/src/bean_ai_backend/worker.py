"""Runs bean's background jobs: `python -m bean_ai_backend.worker`, from the same image as the server.

It isn't traced: nothing that the jobs send to a model goes to Phoenix.
"""

import asyncio
import logging
import signal
import sys
from contextlib import AsyncExitStack

from temporalio.client import (
    Client,
    Schedule,
    ScheduleActionStartWorkflow,
    ScheduleCalendarSpec,
    ScheduleRange,
    ScheduleSpec,
)
from temporalio.worker import Worker

from .core.config import settings
from .core.constants import NIGHTLY_HOUR, NIGHTLY_MINUTE
from .core.database import Sessions, make_sessions, open_engine
from .core.logs import setup_logging
from .core.migrate import migrate
from .lib.temporal import TemporalSettings, connect, keep_schedule
from .lib.vllm import VllmClient
from .services.memory.constants import TIDY_JOB_ID
from .services.memory.tidy_activities import TidyActivities
from .services.memory.tidy_workflow import TidyMemories

logger = logging.getLogger(__name__)

# Below the database pool's size, so an activity never waits for a connection.
MAX_ACTIVITIES = 4


def nightly_tidying(task_queue: str) -> Schedule:
    return Schedule(
        action=ScheduleActionStartWorkflow(
            TidyMemories.run, id=TIDY_JOB_ID, task_queue=task_queue
        ),
        spec=ScheduleSpec(
            calendars=[
                ScheduleCalendarSpec(
                    hour=[ScheduleRange(NIGHTLY_HOUR)],
                    minute=[ScheduleRange(NIGHTLY_MINUTE)],
                )
            ],
            time_zone_name=str(settings.timezone),
        ),
    )


def make_worker(
    client: Client, task_queue: str, sessions: Sessions, vllm: VllmClient | None
) -> Worker:
    tidying = TidyActivities(sessions, vllm)
    return Worker(
        client,
        task_queue=task_queue,
        workflows=[TidyMemories],
        activities=[tidying.people_to_tidy, tidying.tidy_person],
        max_concurrent_activities=MAX_ACTIVITIES,
    )


async def main() -> None:
    # Fails closed: a worker that can't reach Temporal or the database stops, and is restarted.
    temporal = TemporalSettings()
    if not temporal.address:
        sys.exit("TEMPORAL_ADDRESS is not set, so there is no work for the worker")
    if not settings.database_url:
        sys.exit("DATABASE_URL is not set")
    async with AsyncExitStack() as stack:
        engine = await stack.enter_async_context(open_engine(settings.database_url))
        # The server does this too. Whoever comes first does it, and the other waits.
        await migrate(engine)
        vllm = VllmClient.from_env()
        if vllm is not None:
            await stack.enter_async_context(vllm)
        client = await connect(temporal)
        await keep_schedule(client, TIDY_JOB_ID, nightly_tidying(temporal.task_queue))
        stop = asyncio.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(sig, stop.set)
        worker = make_worker(client, temporal.task_queue, make_sessions(engine), vllm)
        async with worker:
            logger.info(
                "Worker started on %s, namespace %s, task queue %s",
                temporal.address,
                temporal.namespace,
                temporal.task_queue,
            )
            await stop.wait()
    logger.info("Worker stopped")


if __name__ == "__main__":
    setup_logging(settings.environment)
    asyncio.run(main())
