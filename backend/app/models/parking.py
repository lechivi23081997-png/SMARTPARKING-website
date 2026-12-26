"""SQLAlchemy models for parking_zones, parking_slots, parking_maps, and parking_map_elements."""

from datetime import datetime

from sqlalchemy import CheckConstraint, Float, ForeignKey, Index, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.types import UTCDateTime, utc_now


class ParkingZone(Base):
    """Parking zone (e.g., A, B, M)."""

    __tablename__ = "parking_zones"
    __table_args__ = (
        CheckConstraint("vehicle_type IN ('car','motorbike')", name="ck_zones_vehicle_type"),
        CheckConstraint("is_active IN (0,1)", name="ck_zones_is_active"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    vehicle_type: Mapped[str] = mapped_column(Text, nullable=False)
    floor: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )


class ParkingSlot(Base):
    """Physical parking slot within a zone."""

    __tablename__ = "parking_slots"
    __table_args__ = (
        CheckConstraint(
            "slot_type IN ('standard','ev','disabled','vip')",
            name="ck_slots_type",
        ),
        CheckConstraint(
            "status IN ('available','occupied','reserved','blocked','maintenance')",
            name="ck_slots_status",
        ),
        CheckConstraint("is_active IN (0,1)", name="ck_slots_is_active"),
        Index("idx_parking_slots_zone_status", "zone_id", "status", "is_active"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    zone_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("parking_zones.id", ondelete="RESTRICT"),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    slot_type: Mapped[str] = mapped_column(Text, nullable=False, default="standard")
    status: Mapped[str] = mapped_column(Text, nullable=False, default="available")
    is_active: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )


class ParkingMap(Base):
    """2D floor plan map (at most one active map per floor)."""

    __tablename__ = "parking_maps"
    __table_args__ = (
        CheckConstraint("width_px > 0", name="ck_maps_width"),
        CheckConstraint("height_px > 0", name="ck_maps_height"),
        CheckConstraint("is_active IN (0,1)", name="ck_maps_is_active"),
        Index(
            "uq_parking_maps_one_active_per_floor",
            "floor",
            unique=True,
            sqlite_where=text("is_active = 1"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    floor: Mapped[str] = mapped_column(Text, nullable=False)
    width_px: Mapped[int] = mapped_column(Integer, nullable=False)
    height_px: Mapped[int] = mapped_column(Integer, nullable=False)
    background_image_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_active: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by_account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )


class ParkingMapElement(Base):
    """2D element on a parking_map, coupling slot_id strictly to element_type='slot'."""

    __tablename__ = "parking_map_elements"
    __table_args__ = (
        CheckConstraint(
            "element_type IN ('slot','lane','gate_in','gate_out','wall','pillar','label')",
            name="ck_map_elements_type",
        ),
        CheckConstraint("width > 0", name="ck_map_elements_width"),
        CheckConstraint("height > 0", name="ck_map_elements_height"),
        CheckConstraint(
            "(element_type = 'slot' AND slot_id IS NOT NULL) OR (element_type != 'slot' AND slot_id IS NULL)",
            name="ck_map_elements_slot_coupling",
        ),
        Index(
            "uq_map_elements_slot_per_map",
            "map_id",
            "slot_id",
            unique=True,
            sqlite_where=text("slot_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    map_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("parking_maps.id", ondelete="CASCADE"),
        nullable=False,
    )
    slot_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("parking_slots.id", ondelete="RESTRICT"),
        nullable=True,
    )
    element_type: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[str | None] = mapped_column(Text, nullable=True)
    x: Mapped[float] = mapped_column(Float, nullable=False)
    y: Mapped[float] = mapped_column(Float, nullable=False)
    width: Mapped[float] = mapped_column(Float, nullable=False)
    height: Mapped[float] = mapped_column(Float, nullable=False)
    rotation_deg: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)
