"""Repositories for devices, cameras, gate_events, and mqtt_outbox."""

from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.devices import Camera, Device, GateEvent, MqttOutbox


class DeviceRepository:
    """Data access helpers for gate/lane hardware devices and cameras."""

    def add_device(self, db: Session, device: Device) -> Device:
        db.add(device)
        db.flush()
        return device

    def get_device_by_id(self, db: Session, device_id: int) -> Device | None:
        return db.get(Device, device_id)

    def list_devices(self, db: Session) -> list[Device]:
        return list(db.scalars(select(Device).order_by(Device.id.asc())))

    def add_camera(self, db: Session, camera: Camera) -> Camera:
        db.add(camera)
        db.flush()
        return camera

    def get_camera_by_id(self, db: Session, camera_id: int) -> Camera | None:
        return db.get(Camera, camera_id)

    def get_camera_by_device_id(self, db: Session, device_id: int) -> Camera | None:
        return db.scalar(select(Camera).where(Camera.device_id == device_id))

    def list_cameras(self, db: Session) -> list[Camera]:
        return list(db.scalars(select(Camera).order_by(Camera.id.asc())))

    def get_active_exit_barrier(self, db: Session) -> Device | None:
        """Return an active exit-lane barrier device (preferring online over offline, excluding maintenance/error)."""
        candidates = list(
            db.scalars(
                select(Device)
                .where(
                    Device.device_type == "barrier",
                    Device.lane_direction.in_(("out", "both")),
                    Device.status.in_(("online", "offline")),
                )
                .order_by(Device.id.asc())
            )
        )
        for dev in candidates:
            if dev.status == "online":
                return dev
        return candidates[0] if candidates else None


class GateEventRepository:
    """Data access helpers for deduplicated gate_events."""

    def add_event(self, db: Session, event: GateEvent) -> GateEvent:
        db.add(event)
        db.flush()
        return event

    def get_by_device_event_id(
        self,
        db: Session,
        device_id: int,
        device_event_id: str,
    ) -> GateEvent | None:
        return db.scalar(
            select(GateEvent).where(
                GateEvent.device_id == device_id,
                GateEvent.device_event_id == device_event_id,
            )
        )

    def list_events(
        self,
        db: Session,
        *,
        device_id: int | None = None,
        session_id: int | None = None,
        limit: int = 100,
    ) -> list[GateEvent]:
        stmt = select(GateEvent)
        if device_id is not None:
            stmt = stmt.where(GateEvent.device_id == device_id)
        if session_id is not None:
            stmt = stmt.where(GateEvent.session_id == session_id)
        stmt = stmt.order_by(GateEvent.occurred_at.desc(), GateEvent.id.desc()).limit(limit)
        return list(db.scalars(stmt))


class MqttOutboxRepository:
    """Data access helpers for durable MQTT outbox command tracking."""

    def add_command(self, db: Session, cmd: MqttOutbox) -> MqttOutbox:
        db.add(cmd)
        db.flush()
        return cmd

    def get_by_command_id(self, db: Session, command_id: str) -> MqttOutbox | None:
        return db.scalar(select(MqttOutbox).where(MqttOutbox.command_id == command_id))

    def list_due_for_dispatch(self, db: Session, now: datetime) -> list[MqttOutbox]:
        return list(
            db.scalars(
                select(MqttOutbox)
                .where(
                    MqttOutbox.status.in_(("pending", "sent")),
                    or_(MqttOutbox.next_retry_at.is_(None), MqttOutbox.next_retry_at <= now),
                )
                .order_by(MqttOutbox.id.asc())
            )
        )

    def list_timed_out_sent(self, db: Session, cutoff: datetime) -> list[MqttOutbox]:
        return list(
            db.scalars(
                select(MqttOutbox)
                .where(
                    MqttOutbox.status == "sent",
                    MqttOutbox.updated_at <= cutoff,
                )
                .order_by(MqttOutbox.id.asc())
            )
        )
