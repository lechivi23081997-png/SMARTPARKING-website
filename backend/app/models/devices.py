"""SQLAlchemy models for devices, cameras, and gate_events."""

from datetime import datetime

from sqlalchemy import CheckConstraint, Float, ForeignKey, Index, Integer, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.types import UTCDateTime, utc_now


class Device(Base):
    """Gate/lane hardware device (camera, barrier, loop_sensor, edge_node)."""

    __tablename__ = "devices"
    __table_args__ = (
        CheckConstraint(
            "device_type IN ('camera','barrier','loop_sensor','edge_node')",
            name="ck_devices_type",
        ),
        CheckConstraint(
            "lane_direction IN ('in','out','both','none')",
            name="ck_devices_lane_direction",
        ),
        CheckConstraint(
            "status IN ('online','offline','maintenance','error')",
            name="ck_devices_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    device_type: Mapped[str] = mapped_column(Text, nullable=False)
    zone_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("parking_zones.id", ondelete="RESTRICT"),
        nullable=True,
    )
    lane_direction: Mapped[str] = mapped_column(Text, nullable=False, default="none")
    mqtt_topic: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="offline")
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    firmware_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )


class Camera(Base):
    """Camera-specific stream and AI configuration (1-1 with devices)."""

    __tablename__ = "cameras"
    __table_args__ = (
        CheckConstraint("fps > 0", name="ck_cameras_fps"),
        CheckConstraint("ai_enabled IN (0,1)", name="ck_cameras_ai_enabled"),
        CheckConstraint(
            "confidence_threshold >= 0.0 AND confidence_threshold <= 1.0",
            name="ck_cameras_confidence",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("devices.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    stream_url: Mapped[str] = mapped_column(Text, nullable=False)
    resolution: Mapped[str] = mapped_column(Text, nullable=False)
    fps: Mapped[int] = mapped_column(Integer, nullable=False)
    ai_enabled: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    confidence_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.85)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )


class GateEvent(Base):
    """Gate/lane event with MQTT deduplication and strict sensor confirmation check."""

    __tablename__ = "gate_events"
    __table_args__ = (
        CheckConstraint("lane_direction IN ('in','out')", name="ck_gate_events_lane"),
        CheckConstraint(
            "event_type IN ('plate_detected','face_detected','entry_requested',"
            "'exit_requested','barrier_open_commanded','vehicle_passed_confirmed',"
            "'barrier_closed','sensor_timeout','access_denied','manual_override')",
            name="ck_gate_events_type",
        ),
        CheckConstraint("sensor_confirmed IN (0,1)", name="ck_gate_events_sensor_bool"),
        CheckConstraint(
            "sensor_confirmed = 0 OR event_type = 'vehicle_passed_confirmed'",
            name="ck_gate_events_sensor_only_passed",
        ),
        UniqueConstraint("device_id", "device_event_id", name="uq_gate_events_device_event"),
        Index("idx_gate_events_time", text("occurred_at DESC")),
        Index("idx_gate_events_session", "session_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("devices.id", ondelete="RESTRICT"),
        nullable=False,
    )
    device_event_id: Mapped[str] = mapped_column(Text, nullable=False)
    session_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("parking_sessions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    operator_account_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=True,
    )
    lane_direction: Mapped[str] = mapped_column(Text, nullable=False)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    detected_plate: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    snapshot_image_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    sensor_confirmed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    payload_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)


class MqttOutbox(Base):
    """Durable SQLite MQTT command outbox surviving Backend restarts."""

    __tablename__ = "mqtt_outbox"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','sent','acked','timeout','failed')",
            name="ck_mqtt_outbox_status",
        ),
        CheckConstraint("retry_count >= 0", name="ck_mqtt_outbox_retry_count"),
        CheckConstraint("max_retries >= 0", name="ck_mqtt_outbox_max_retries"),
        Index("idx_mqtt_outbox_status_retry", "status", "next_retry_at"),
        Index("idx_mqtt_outbox_device", "device_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    command_id: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    device_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("devices.id", ondelete="RESTRICT"),
        nullable=False,
    )
    gate_event_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("gate_events.id", ondelete="RESTRICT"),
        nullable=True,
    )
    topic: Mapped[str] = mapped_column(Text, nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    next_retry_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    ack_received_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )
