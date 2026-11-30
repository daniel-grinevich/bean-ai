from dataclasses import dataclass

from psycopg_pool import AsyncConnectionPool

from ..forgejo import ForgejoClient
from ..repos import RepoSource
from ..services.users import User


@dataclass
class AgentDeps:
    """What one run brings with it, as `ctx.deps` in tools. Built per chat turn, not per server.

    The cached agents are shared by everyone, so anything that differs per user or conversation
    (who is asking, which repository) goes here rather than into the agent.
    """

    # Who is asking. Required: no agent runs without a logged-in user.
    user: User
    # bean's Postgres, for tools that record what they did (services.app_requests,
    # services.pull_requests). Take a connection with `async with db.connection() as conn:`.
    db: AsyncConnectionPool
    repo: RepoSource | None = None
    # bean-bot (write:repository, write:issue, read:organization): reads repos, pushes bean/*
    # branches, opens PRs. None when FORGEJO_URL or FORGEJO_TOKEN isn't set.
    forgejo: ForgejoClient | None = None
    # bean-perms (apps Owners, read:organization only): asks Forgejo who is in which team, for the
    # permission checks. None when FORGEJO_URL or FORGEJO_PERMS_TOKEN isn't set.
    forgejo_perms: ForgejoClient | None = None
