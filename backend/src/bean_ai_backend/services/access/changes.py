"""The record of who changed what people can use."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...models.access import AccessAction, AccessChange, Group
from ...models.user import User
from .constants import CHANGES_SHOWN


def record(
    session: AsyncSession,
    by: User,
    action: AccessAction,
    target: User | Group,
    detail: str = "",
) -> None:
    """In the same transaction as the change, so there is never one without the other."""
    is_person = isinstance(target, User)
    session.add(
        AccessChange(
            changed_by=by.id,
            action=action,
            target_kind="person" if is_person else "group",
            target=target.email if is_person else target.name,
            detail=detail,
        )
    )


@dataclass(frozen=True)
class Change:
    change: AccessChange
    changed_by: str


async def latest(session: AsyncSession) -> list[Change]:
    rows = await session.execute(
        select(AccessChange, User.email)
        .join(User, User.id == AccessChange.changed_by)
        .order_by(AccessChange.created_at.desc(), AccessChange.id)
        .limit(CHANGES_SHOWN)
    )
    return [Change(change, email) for change, email in rows]
