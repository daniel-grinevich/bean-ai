"""What a person may use. Worked out once, when their message arrives."""

from typing import Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

# `control` includes `use`. For the GPUs, `use` is chatting with what is loaded.
Level = Literal["use", "control"]


async def work_out(session: AsyncSession, user_id: UUID) -> dict[str, Level]:
    """The names of the connections this user has, with their level. Nothing until grants exist."""
    return {}
