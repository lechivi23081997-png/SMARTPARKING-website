"""SQLAlchemy models for vehicles and vehicle_plate_change_requests."""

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


class Vehicle(Base):
    """Registered user vehicle (account_id NOT NULL) or walk-in vehicle (account_id NULL)."""

    __tablename__ = "vehicles"
    __table_args__ = (
        CheckConstraint("vehicle_type IN ('car','motorbike')", name="ck_vehicles_type"),
        CheckConstraint("is_active IN (0,1)", name="ck_vehicles_is_active"),
        UniqueConstraint("id", "account_id", name="uq_vehicles_id_account"),
        Index(
            "uq_vehicles_one_active_per_account",
            "account_id",
            unique=True,
            sqlite_where=text("is_active = 1 AND account_id IS NOT NULL"),
        ),
        Index(
            "uq_vehicles_active_plate",
            "plate_number",
            unique=True,
            sqlite_where=text("is_active = 1"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=True,
    )
    plate_number: Mapped[str] = mapped_column(Text, nullable=False)
    vehicle_type: Mapped[str] = mapped_column(Text, nullable=False)
    brand: Mapped[str | None] = mapped_column(Text, nullable=True)
    model: Mapped[str | None] = mapped_column(Text, nullable=True)
    color: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )


class VehiclePlateChangeRequest(Base):
    """User request to change vehicle plate/type, reviewed by Admin."""

    __tablename__ = "vehicle_plate_change_requests"
    __table_args__ = (
        CheckConstraint("old_vehicle_type IN ('car','motorbike')", name="ck_plate_req_old_type"),
        CheckConstraint("new_vehicle_type IN ('car','motorbike')", name="ck_plate_req_new_type"),
        CheckConstraint(
            "status IN ('pending','approved','rejected','cancelled')",
            name="ck_plate_req_status",
        ),
        ForeignKeyConstraint(
            ["vehicle_id", "requested_by_account_id"],
            ["vehicles.id", "vehicles.account_id"],
            ondelete="RESTRICT",
            name="fk_plate_req_vehicle_owner",
        ),
        Index(
            "uq_plate_req_pending_vehicle",
            "vehicle_id",
            unique=True,
            sqlite_where=text("status = 'pending'"),
        ),
        Index("idx_plate_req_status_created", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    vehicle_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("vehicles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    requested_by_account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    old_plate_number: Mapped[str] = mapped_column(Text, nullable=False)
    old_vehicle_type: Mapped[str] = mapped_column(Text, nullable=False)
    new_plate_number: Mapped[str] = mapped_column(Text, nullable=False)
    new_vehicle_type: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_image_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    reviewed_by_account_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=True,
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
