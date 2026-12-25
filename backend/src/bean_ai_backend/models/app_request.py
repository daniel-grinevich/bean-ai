from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from ..core.database import Base

AppTemplate = Literal["template-static", "template-dynamic", "template-tanstack"]
Status = Literal["opening", "failed", "open", "merged", "closed"]


class AppRequest(Base):
    """One catalog PR (apps/<name>.json in Forgejo apps/catalog) bean-bot opened for someone."""

    __tablename__ = "app_requests"
    __table_args__ = (
        # The reconciler's name_re; reserved names are checked there, not here.
        CheckConstraint(
            "name ~ '^[a-z]([a-z0-9-]{0,28}[a-z0-9])?$'", name="app_requests_name_check"
        ),
        CheckConstraint(
            "template in ('template-static', 'template-dynamic', 'template-tanstack')",
            name="app_requests_template_check",
        ),
        CheckConstraint(
            "status in ('opening', 'failed', 'open', 'merged', 'closed')",
            name="app_requests_status_check",
        ),
        CheckConstraint(
            "catalog_pr_number > 0", name="app_requests_catalog_pr_number_check"
        ),
        CheckConstraint(
            "(status in ('open', 'merged', 'closed'))"
            " = (catalog_pr_number is not null and catalog_pr_url is not null)",
            name="app_requests_check",
        ),
        CheckConstraint(
            "(status = 'failed') = (error is not null)", name="app_requests_check1"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    # Audit rows keep their user.
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    conversation_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL")
    )
    name: Mapped[str]
    template: Mapped[AppTemplate] = mapped_column(Text)
    description: Mapped[str]
    status: Mapped[Status] = mapped_column(Text)
    catalog_pr_number: Mapped[int | None]
    catalog_pr_url: Mapped[str | None]
    error: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


# One live request per name; a failed or closed one doesn't block asking again.
Index(
    "app_requests_live_name",
    AppRequest.name,
    unique=True,
    postgresql_where=text("status <> 'failed' and status <> 'closed'"),
)
Index("app_requests_user", AppRequest.user_id, AppRequest.created_at.desc())
