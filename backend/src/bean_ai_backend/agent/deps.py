from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..forgejo import ForgejoClient
from ..repos import RepoSource
from ..services.users import User

if TYPE_CHECKING:
    from psycopg_pool import AsyncConnectionPool


@dataclass
class AgentDeps:
    """What one run brings with it, as `ctx.deps` in tools. Built per chat turn, not per server.

    The cached agents are shared by everyone, so anything that differs per user or conversation
    (who is asking, which repository) goes here rather than into the agent.
    """

    # STAND-IN for feat/bean-users-store: there `user` and `db` are required (no run without a
    # logged-in user). The None defaults exist only so this branch runs before that merge.
    user: User | None = None
    db: "AsyncConnectionPool | None" = None
    repo: RepoSource | None = None
    # bean-bot (write:repository, write:issue, read:organization): reads repos, pushes bean/*
    # branches, opens PRs. None when FORGEJO_URL or FORGEJO_TOKEN isn't set.
    forgejo: ForgejoClient | None = None
    # bean-perms (apps Owners, read:organization only): asks Forgejo who is in which team, for the
    # permission checks. None when FORGEJO_URL or FORGEJO_PERMS_TOKEN isn't set.
    forgejo_perms: ForgejoClient | None = None
