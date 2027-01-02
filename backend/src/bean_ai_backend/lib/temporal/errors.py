"""Keeps people's text out of Temporal, which stores the message and traceback of every failed
activity and shows them in a web page without a login."""

import logging
from collections.abc import Awaitable, Callable
from functools import wraps

from temporalio.exceptions import ApplicationError

logger = logging.getLogger(__name__)


def without_details[**P, T](
    activity: Callable[P, Awaitable[T]],
) -> Callable[P, Awaitable[T]]:
    """Put this under @activity.defn. The real error goes to bean's own log."""

    @wraps(activity)
    async def run(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            return await activity(*args, **kwargs)
        except Exception as e:
            logger.exception("the activity %s failed", activity.__name__)
            # from None: the cause would be stored too.
            raise ApplicationError(
                "The activity failed; the worker's log says why.", type=type(e).__name__
            ) from None

    return run
