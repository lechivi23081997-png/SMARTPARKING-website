"""SQLAlchemy models for roles, accounts, and user_profiles."""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.types import UTCDateTime, utc_now


class Role(Base):
    """System RBAC role (user, operator, admin)."""

    __tablename__ = "roles"
    __table_args__ = (
        CheckConstraint("code IN ('user','operator','admin')", name="ck_roles_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)


class Account(Base):
    """User/Operator/Admin account authenticating via unique phone + password_hash."""

    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active','locked','suspended','deleted')",
            name="ck_accounts_status",
        ),
        Index("idx_accounts_role_status", "role_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    role_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("roles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    phone: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str | None] = mapped_column(Text, nullable=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="active")
    token_revoked_before: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )


from sqlalchemy import text  # noqa: E402

Index(
    "uq_accounts_active_phone",
    Account.phone,
    unique=True,
    sqlite_where=text("status != 'deleted'"),
)
Index(
    "uq_accounts_active_email",
    Account.email,
    unique=True,
    sqlite_where=text("email IS NOT NULL AND status != 'deleted'"),
)


class UserProfile(Base):
    """Personal profile (1-1 with accounts; does not duplicate phone)."""

    __tablename__ = "user_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    avatar_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )


class RevokedToken(Base):
    """Durable JWT revocation store surviving Backend restarts (SQLite Single-Writer)."""

    __tablename__ = "revoked_tokens"
    __table_args__ = (
        Index("idx_revoked_tokens_account", "account_id"),
        Index("idx_revoked_tokens_expires", "expires_at"),
    )

    jti: Mapped[str] = mapped_column(Text, primary_key=True)
    account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    revoked_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
