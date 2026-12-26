"""SQLAlchemy model for pricing_configs."""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.types import UTCDateTime, utc_now


class PricingConfig(Base):
    """Zone-specific or default pricing configuration with non-overlapping effective windows."""

    __tablename__ = "pricing_configs"
    __table_args__ = (
        CheckConstraint("vehicle_type IN ('car','motorbike')", name="ck_pricing_vehicle_type"),
        CheckConstraint("base_minutes >= 0", name="ck_pricing_base_minutes"),
        CheckConstraint("base_fee_vnd >= 0", name="ck_pricing_base_fee"),
        CheckConstraint("extra_unit_minutes > 0", name="ck_pricing_extra_unit_minutes"),
        CheckConstraint("extra_unit_fee_vnd >= 0", name="ck_pricing_extra_unit_fee"),
        CheckConstraint("grace_period_minutes >= 0", name="ck_pricing_grace_period"),
        CheckConstraint(
            "minimum_fee_vnd IS NULL OR minimum_fee_vnd >= 0",
            name="ck_pricing_minimum_fee",
        ),
        CheckConstraint(
            "daily_max_fee_vnd IS NULL OR daily_max_fee_vnd >= 0",
            name="ck_pricing_daily_max",
        ),
        CheckConstraint(
            "overnight_fee_vnd IS NULL OR overnight_fee_vnd >= 0",
            name="ck_pricing_overnight_fee",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="ck_pricing_effective_window",
        ),
        CheckConstraint("is_active IN (0,1)", name="ck_pricing_is_active"),
        Index(
            "uq_pricing_one_open_active",
            "vehicle_type",
            text("COALESCE(zone_id, 0)"),
            unique=True,
            sqlite_where=text("is_active = 1 AND effective_to IS NULL"),
        ),
        Index(
            "idx_pricing_lookup",
            "vehicle_type",
            "zone_id",
            "is_active",
            "effective_from",
            "effective_to",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    zone_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("parking_zones.id", ondelete="RESTRICT"),
        nullable=True,
    )
    vehicle_type: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    base_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    base_fee_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    extra_unit_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    extra_unit_fee_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    grace_period_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    minimum_fee_vnd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    daily_max_fee_vnd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    overnight_fee_vnd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    effective_from: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    effective_to: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    is_active: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by_account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
