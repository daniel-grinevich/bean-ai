"""What a Forgejo user may do on an `apps` repo, asked live as bean-perms. Never cached.

bean-bot's own token can't answer this: GET /repos/{o}/{r}/collaborators/{user}/permission is
refused unless the caller is a site admin, a repo admin or the user asked about, and even then it
returns one repo-wide mode, which for a team with per-unit rights is the lowest of its units
(Forgejo v15.0.11 routers/api/v1/repo/collaborators.go). Access to `apps` is by team only (the
reconciler removes direct collaborators), so this works it out the way Forgejo does
(models/perm/access/repo_permission.go): a member of an admin or owner team gets that level on
every unit; otherwise each unit's level is the highest any of the user's teams with the repo has.

bean-perms is in `apps` Owners with a read:organization token, which is what reading another
team's members takes (routers/api/v1/permissions/req_team_membership.go).
"""

from collections.abc import Mapping
from dataclasses import dataclass

from .client import ForgejoClient, Team

LEVELS = {"none": 0, "read": 1, "write": 2, "admin": 3, "owner": 4}


class AccessDenied(Exception):
    """The user lacks a level a tool needs. The message says which, for the person to read."""


class UnknownForgejoUser(Exception):
    """No single `apps` member matches the bean user's email. The message says why."""


def _level(name: str) -> int:
    # An unknown level counts as none: fail closed.
    return LEVELS.get(name, 0)


@dataclass(frozen=True)
class UserAccess:
    """One user's team memberships in an org, read once per tool call."""

    perms: ForgejoClient
    org: str
    username: str
    teams: tuple[Team, ...]  # only the teams the user is in

    @classmethod
    async def load(cls, perms: ForgejoClient, org: str, username: str) -> "UserAccess":
        teams = [
            team
            for team in await perms.list_org_teams(org)
            if await perms.is_team_member(team.id, username)
        ]
        return cls(perms, org, username, tuple(teams))

    async def levels(self, repo: str) -> dict[str, int]:
        """The user's level per unit on `repo`; units missing from the result are none."""
        have: dict[str, int] = {}
        for team in self.teams:
            if not (
                team.includes_all_repositories
                or await self.perms.team_has_repo(team.id, self.org, repo)
            ):
                continue
            if _level(team.permission) >= LEVELS["admin"]:
                return {"*": _level(team.permission)}
            for unit, level in team.units_map.items():
                have[unit] = max(have.get(unit, 0), _level(level))
        return have

    async def _missing(self, repo: str, need: Mapping[str, str]) -> list[str]:
        have = await self.levels(repo)
        return [
            f"{unit}: {level} (you have {_name(have.get('*', have.get(unit, 0)))})"
            for unit, level in need.items()
            if have.get("*", have.get(unit, 0)) < _level(level)
        ]

    async def allows(self, repo: str, need: Mapping[str, str]) -> bool:
        """Whether the user has at least `need` (unit -> level) on `repo`."""
        return not await self._missing(repo, need)

    async def require(self, repo: str, need: Mapping[str, str]) -> None:
        """Raise AccessDenied unless the user has at least `need` (unit -> level) on `repo`."""
        missing = await self._missing(repo, need)
        if missing:
            raise AccessDenied(
                f"Forgejo user {self.username} doesn't have the access this needs on "
                f"{self.org}/{repo}: {'; '.join(missing)}. A maintainer can add you to a team in "
                f"the {self.org} org."
            )


def _name(level: int) -> str:
    return next(name for name, value in LEVELS.items() if value == level)


async def find_username(perms: ForgejoClient, org: str, email: str) -> str:
    """The one `org` member whose email equals `email` (case-insensitive). Raises UnknownForgejoUser."""
    wanted = email.strip().casefold()
    matches = [
        m.login
        for m in await perms.list_org_members(org)
        if m.email.strip().casefold() == wanted
    ]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise UnknownForgejoUser(
            f"No member of the Forgejo org {org} has the email {email}. Log in to Forgejo once "
            f"with SSO and ask a maintainer to add you to a team in {org}. If your Forgejo email "
            f"is hidden (Forgejo: Settings > Account > hide email address), bean can't see it."
        )
    raise UnknownForgejoUser(
        f"More than one member of the Forgejo org {org} has the email {email} "
        f"({', '.join(sorted(matches))}), so bean can't tell which one you are. Ask a maintainer "
        f"to fix the duplicate."
    )
