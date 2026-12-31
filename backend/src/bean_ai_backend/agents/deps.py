from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends

from ..core.auth import CurrentUserDep
from ..core.connections import ConnectionsDep
from ..core.database import Sessions, SessionsDep
from ..lib.code_repos import RepoSource
from ..lib.forgejo import Forgejo
from ..lib.storage import StorageClient
from ..models.user import User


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


def get_agent_deps(
    user: CurrentUserDep, sessions: SessionsDep, connections: ConnectionsDep
) -> AgentDeps:
    return AgentDeps(
        user=user,
        sessions=sessions,
        forgejo=connections.forgejo,
        storage=connections.storage,
    )


AgentDepsDep = Annotated[AgentDeps, Depends(get_agent_deps)]
