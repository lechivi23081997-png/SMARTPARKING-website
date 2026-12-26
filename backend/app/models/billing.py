"""SQLAlchemy models for payments, payment_transactions, and refunds."""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.types import UTCDateTime, utc_now


class Payment(Base):
    """Payment invoice for a parking_session."""

    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("amount_vnd >= 0", name="ck_payments_amount"),
        CheckConstraint(
            "method IN ('qr_bank','cash','wallet','manual')",
            name="ck_payments_method",
        ),
        CheckConstraint(
            "status IN ('pending','processing','paid','failed','expired','cancelled')",
            name="ck_payments_status",
        ),
        Index(
            "uq_payments_one_pending_per_session",
            "session_id",
            unique=True,
            sqlite_where=text("status IN ('pending','processing')"),
        ),
        Index("idx_payments_session_status", "session_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    payment_code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    session_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("parking_sessions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    account_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=True,
    )
    amount_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    method: Mapped[str] = mapped_column(Text, nullable=False)
    qr_payload: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )


class PaymentTransaction(Base):
    """Individual gateway/webhook/verification attempt for a payment."""

    __tablename__ = "payment_transactions"
    __table_args__ = (
        CheckConstraint("amount_vnd >= 0", name="ck_payment_tx_amount"),
        CheckConstraint(
            "tx_type IN ('charge','verify','webhook')",
            name="ck_payment_tx_type",
        ),
        CheckConstraint(
            "status IN ('initiated','success','failed','timeout')",
            name="ck_payment_tx_status",
        ),
        Index(
            "uq_tx_provider_tx",
            "provider",
            "provider_tx_id",
            unique=True,
            sqlite_where=text("provider_tx_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    payment_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("payments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    provider_tx_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    amount_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    tx_type: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    raw_response_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)


class Refund(Base):
    """Refund request and lifecycle independent from payments.status."""

    __tablename__ = "refunds"
    __table_args__ = (
        CheckConstraint("amount_vnd > 0", name="ck_refunds_amount"),
        CheckConstraint(
            "status IN ('requested','approved','processing','completed','rejected','failed')",
            name="ck_refunds_status",
        ),
        Index("idx_refunds_payment_status", "payment_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    refund_code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    payment_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("payments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    requested_by_account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    approved_by_account_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=True,
    )
    amount_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="requested")
    provider_refund_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )
