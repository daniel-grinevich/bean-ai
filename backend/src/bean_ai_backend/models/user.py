from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, Index, false, func
from sqlalchemy.orm import Mapped, mapped_column

from ..core.database import Base


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("zitadel_sub <> ''", name="users_zitadel_sub_check"),
        CheckConstraint("email <> ''", name="users_email_check"),
        CheckConstraint(
            "forgejo_username ~ '^[A-Za-z0-9._-]+$'",
            name="users_forgejo_username_check",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    # Zitadel's `sub` (oauth2-proxy's X-Forwarded-User).
    zitadel_sub: Mapped[str] = mapped_column(unique=True)
    email: Mapped[str]
    # None until resolved from Forgejo (an `apps` org member with this email).
    forgejo_username: Mapped[str | None]
    # Manages people and what they can use. Gives no connections by itself.
    is_admin: Mapped[bool] = mapped_column(server_default=false())
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(server_default=func.now())


# Forgejo usernames are unique ignoring case, so two bean users can't map to one account.
Index("users_forgejo_username_key", func.lower(User.forgejo_username), unique=True)
