from temporalio.client import Client

from .config import TemporalSettings


async def connect(settings: TemporalSettings) -> Client:
    """Raises RuntimeError if Temporal doesn't answer."""
    return await Client.connect(settings.address, namespace=settings.namespace)
