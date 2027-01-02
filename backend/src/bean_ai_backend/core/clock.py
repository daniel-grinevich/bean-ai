from datetime import date, datetime

from .config import settings


def today() -> date:
    """The date where bean's users are, not where the server is."""
    return datetime.now(settings.timezone).date()
