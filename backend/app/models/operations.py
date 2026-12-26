"""SQLAlchemy models for bookings and parking_sessions."""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.types import UTCDateTime, utc_now


class Booking(Base):
    """Slot reservation for a registered user vehicle with 15-minute grace period."""

    __tablename__ = "bookings"
    __table_args__ = (
        CheckConstraint("reserved_end_at > reserved_start_at", name="ck_bookings_time_window"),
        CheckConstraint(
            "status IN ('pending','confirmed','checked_in','expired','cancelled','no_show')",
            name="ck_bookings_status",
        ),
        ForeignKeyConstraint(
            ["vehicle_id", "account_id"],
            ["vehicles.id", "vehicles.account_id"],
            ondelete="RESTRICT",
            name="fk_bookings_vehicle_owner",
        ),
        UniqueConstraint("id", "vehicle_id", "slot_id", name="uq_bookings_id_vehicle_slot"),
        Index(
            "idx_bookings_slot_window",
            "slot_id",
            "status",
            "reserved_start_at",
            "reserved_end_at",
        ),
        Index("idx_bookings_account_created", "account_id", text("created_at DESC")),
        Index("idx_bookings_grace_expiry", "status", "grace_expires_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    booking_code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    vehicle_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("vehicles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    slot_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("parking_slots.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reserved_start_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    reserved_end_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    grace_expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )


class ParkingSession(Base):
    """Actual parking session with pricing snapshot and sensor-confirmed entry/exit."""

    __tablename__ = "parking_sessions"
    __table_args__ = (
        CheckConstraint("estimated_fee_vnd >= 0", name="ck_sessions_estimated_fee"),
        CheckConstraint(
            "final_fee_vnd IS NULL OR final_fee_vnd >= 0",
            name="ck_sessions_final_fee",
        ),
        CheckConstraint(
            "status IN ('active','paid_waiting_exit','exited_unpaid','completed','cancelled','disputed')",
            name="ck_sessions_status",
        ),
        ForeignKeyConstraint(
            ["vehicle_id", "account_id"],
            ["vehicles.id", "vehicles.account_id"],
            ondelete="RESTRICT",
            name="fk_sessions_vehicle_owner",
        ),
        ForeignKeyConstraint(
            ["booking_id", "vehicle_id", "slot_id"],
            ["bookings.id", "bookings.vehicle_id", "bookings.slot_id"],
            ondelete="RESTRICT",
            name="fk_sessions_booking_match",
        ),
        Index(
            "uq_sessions_one_active_per_vehicle",
            "vehicle_id",
            unique=True,
            sqlite_where=text("status IN ('active','paid_waiting_exit')"),
        ),
        Index("idx_sessions_slot_active", "slot_id", "status"),
        Index("idx_sessions_vehicle_unpaid", "vehicle_id", "status"),
        Index("idx_sessions_status_checkin", "status", text("check_in_at DESC")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    vehicle_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("vehicles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    account_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=True,
    )
    booking_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("bookings.id", ondelete="RESTRICT"),
        nullable=True,
        unique=True,
    )
    slot_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("parking_slots.id", ondelete="RESTRICT"),
        nullable=False,
    )
    pricing_config_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("pricing_configs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    snapshot_pricing_name: Mapped[str] = mapped_column(Text, nullable=False)
    snapshot_base_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_base_fee_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_extra_unit_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_extra_unit_fee_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_minimum_fee_vnd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    snapshot_daily_max_fee_vnd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    snapshot_overnight_fee_vnd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    snapshot_pricing_json: Mapped[str] = mapped_column(Text, nullable=False)
    entry_plate_number: Mapped[str] = mapped_column(Text, nullable=False)
    entry_image_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    exit_image_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    check_in_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    check_out_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    estimated_fee_vnd: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    final_fee_vnd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="active")
    created_by_operator_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=True,
    )
    closed_by_operator_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )
