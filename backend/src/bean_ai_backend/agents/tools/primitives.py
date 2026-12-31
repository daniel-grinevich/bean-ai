"""The few tools every agent always has. Anything specialised belongs in a skill, loaded on demand.

Stubs, in the order to build them. The docstrings are what the model reads, so they matter as much
as the code. Nothing here reaches an agent until Primitives is in CAPABILITY_TYPES and agents.yaml.
"""

from dataclasses import dataclass
from uuid import UUID

from pydantic_ai import FunctionToolset, RunContext
from pydantic_ai.capabilities import AbstractCapability

from ..deps import AgentDeps

primitives: FunctionToolset[AgentDeps] = FunctionToolset()


@primitives.tool
async def search_history(ctx: RunContext[AgentDeps], query: str) -> str:

    search_messages()
    raise NotImplementedError


@primitives.tool
async def read_messages(
    ctx: RunContext[AgentDeps], conversation_id: UUID, start: int, end: int
) -> str:
    """Read part of a past chat in full. Use it after `search_history`, to see what was said around
    a match.

    Args:
        conversation_id: The chat id from a `search_history` result.
        start: Position of the first message to read.
        end: Position of the last message to read, included.
    """
    # TODO: get_messages(session, user_id, conversation_id, start, end) in services/chat/history.py.
    # The model picks the id, so filter by user_id here too. Cap how many messages come back.
    raise NotImplementedError


@primitives.tool
async def cluster_status(
    ctx: RunContext[AgentDeps], namespace: str | None = None
) -> str:
    """See what is running on the home cluster and what is unhealthy. Look-only: it can't change
    anything.

    Args:
        namespace: Only this namespace, e.g. `vllm`. Leave it out for a summary of all of them.
    """
    # TODO: needs a client in lib/ and a read-only service account in rainbow-road (no Secrets).
    raise NotImplementedError


@dataclass
class Primitives(AbstractCapability[AgentDeps]):
    """Past chats and cluster status. In agents.yaml: `capabilities: [Primitives]`."""

    def get_toolset(self) -> FunctionToolset[AgentDeps]:
        return primitives
