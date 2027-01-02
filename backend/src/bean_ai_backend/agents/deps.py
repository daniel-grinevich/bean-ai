from dataclasses import dataclass, field
from typing import Annotated
from uuid import UUID

from fastapi import Depends

from ..core.auth import CurrentUserDep
from ..core.connections import ConnectionsDep
from ..core.database import Sessions, SessionsDep
from ..lib.code_repos import RepoSource
from ..lib.forgejo import Forgejo
from ..lib.grinder import GrinderClient
from ..lib.plugins import Plugins
from ..lib.storage import StorageClient
from ..models.user import User
from ..services.access.access import Level
from ..services.chat.budget import Budget
from ..services.chat.thread import Thread


@dataclass
class AgentDeps:
    """What one run brings with it, as `ctx.deps` in tools. Built per chat turn, not per server.

    The cached agents are shared by everyone, so anything that differs per user or conversation
    (who is asking, which repository) goes here rather than into the agent.
    """

    # Who is asking. Required: no agent runs without a logged-in user.
    user: User
    # bean's Postgres, for tools that record what they did (services/apps/). One unit of work per step: `async with sessions.begin() as session:`.
    sessions: Sessions
    repo: RepoSource | None = None
    # None when any of FORGEJO_URL, FORGEJO_TOKEN and FORGEJO_PERMS_TOKEN isn't set.
    forgejo: Forgejo | None = None
    # None when STORAGE_URL isn't set; then there are no files either.
    storage: StorageClient | None = None
    # None when GRINDER_URL or GRINDER_API_KEY isn't set; then earlier chats are searched by words.
    grinder: GrinderClient | None = None
    # Every plugin this server has. What this person may use of them is in `allowed`.
    plugins: Plugins = field(default_factory=Plugins)
    # The chat this run is in, set by the turn.
    conversation_id: UUID | None = None
    # The connections this person has, by name, set by the turn. Anything not in here doesn't exist
    # for them.
    allowed: dict[str, Level] = field(default_factory=dict)
    # What this turn shows of its chat, set by the turn. Without a turn there is no chat to shorten, so
    # the default only keeps a run below the biggest models' limits.
    thread: Thread = field(default_factory=lambda: Thread(Budget(room=900_000)))
    # Facts about the user that a tool noted during this run; the turn shows them under the reply.
    noted: list[UUID] = field(default_factory=list)


def get_agent_deps(
    user: CurrentUserDep, sessions: SessionsDep, connections: ConnectionsDep
) -> AgentDeps:
    return AgentDeps(
        user=user,
        sessions=sessions,
        forgejo=connections.forgejo,
        storage=connections.storage,
        grinder=connections.grinder,
        plugins=connections.plugins,
    )


AgentDepsDep = Annotated[AgentDeps, Depends(get_agent_deps)]
