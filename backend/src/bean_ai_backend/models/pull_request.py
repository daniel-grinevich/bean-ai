from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..core.database import Base

Status = Literal["opening", "failed", "open", "merged", "closed"]


class AgentPullRequest(Base):
    """A PR bean-bot opened on a code repo for someone. Catalog PRs are AppRequests."""

    __tablename__ = "agent_pull_requests"
    __table_args__ = (
        UniqueConstraint("repo_owner", "repo_name", "pr_number"),
        CheckConstraint(
            "repo_owner <> ''", name="agent_pull_requests_repo_owner_check"
        ),
        CheckConstraint("repo_name <> ''", name="agent_pull_requests_repo_name_check"),
        CheckConstraint(
            "head_branch <> ''", name="agent_pull_requests_head_branch_check"
        ),
        CheckConstraint(
            "base_branch <> ''", name="agent_pull_requests_base_branch_check"
        ),
        CheckConstraint("pr_number > 0", name="agent_pull_requests_pr_number_check"),
        CheckConstraint(
            "status in ('opening', 'failed', 'open', 'merged', 'closed')",
            name="agent_pull_requests_status_check",
        ),
        CheckConstraint(
            "(status in ('open', 'merged', 'closed'))"
            " = (pr_number is not null and pr_url is not null)",
            name="agent_pull_requests_check",
        ),
        CheckConstraint(
            "(status = 'failed') = (error is not null)",
            name="agent_pull_requests_check1",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    conversation_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL")
    )
    app_request_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("app_requests.id", ondelete="SET NULL")
    )
    repo_owner: Mapped[str]
    repo_name: Mapped[str]
    head_branch: Mapped[str]
    base_branch: Mapped[str] = mapped_column(server_default="main")
    pr_number: Mapped[int | None]
    pr_url: Mapped[str | None]
    status: Mapped[Status] = mapped_column(Text)
    error: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


Index(
    "agent_pull_requests_user",
    AgentPullRequest.user_id,
    AgentPullRequest.created_at.desc(),
)
