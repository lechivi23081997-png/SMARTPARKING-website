"""Gate hardware Device and Camera configuration & heartbeat service."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import begin_immediate
from app.core.exceptions import ConflictError, NotFoundError, UnprocessableError, map_integrity_error
from app.core.types import utc_now
from app.models.devices import Camera, Device
from app.repositories.device_repo import DeviceRepository
from app.repositories.parking_repo import ParkingRepository
from app.services.audit_log_service import AuditLogService

ALLOWED_DEVICE_TYPES = ("camera", "barrier", "loop_sensor", "edge_node")


class DeviceCameraService:
    """Manages gate/lane devices (rejecting slot_sensor) and 1-1 camera settings."""

    def __init__(
        self,
        device_repo: DeviceRepository | None = None,
        parking_repo: ParkingRepository | None = None,
        audit: AuditLogService | None = None,
    ) -> None:
        self.device_repo = device_repo or DeviceRepository()
        self.parking_repo = parking_repo or ParkingRepository()
        self.audit = audit or AuditLogService()

    def list_devices(self, db: Session) -> list[Device]:
        return self.device_repo.list_devices(db)

    def list_cameras(self, db: Session) -> list[Camera]:
        return self.device_repo.list_cameras(db)

    def admin_create_device(
        self,
        db: Session,
        *,
        admin_account_id: int,
        device_code: str,
        name: str,
        device_type: str,
        zone_id: int | None = None,
        lane_direction: str = "none",
        mqtt_topic: str | None = None,
        firmware_version: str | None = None,
    ) -> Device:
        if device_type not in ALLOWED_DEVICE_TYPES:
            raise UnprocessableError(
                f"Device type {device_type!r} is not supported (slot_sensor is excluded in MVP).",
                code="INVALID_DEVICE_TYPE",
            )
        clean_code = device_code.strip().upper()
        try:
            with begin_immediate(db):
                if zone_id is not None and self.parking_repo.get_zone_by_id(db, zone_id) is None:
                    raise NotFoundError("Parking zone not found.", code="ZONE_NOT_FOUND")
                device = Device(
                    device_code=clean_code,
                    name=name.strip(),
                    device_type=device_type,
                    zone_id=zone_id,
                    lane_direction=lane_direction,
                    mqtt_topic=mqtt_topic.strip() if mqtt_topic else None,
                    status="offline",
                    firmware_version=firmware_version.strip() if firmware_version else None,
                )
                self.device_repo.add_device(db, device)
                self.audit.record(
                    db,
                    actor_account_id=admin_account_id,
                    actor_role="admin",
                    action="DEVICE_CREATED",
                    entity_type="device",
                    entity_id=device.id,
                    after={"device_code": clean_code, "device_type": device_type},
                )
                db.refresh(device)
                return device
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def admin_create_camera(
        self,
        db: Session,
        *,
        admin_account_id: int,
        device_id: int,
        stream_url: str,
        resolution: str,
        fps: int,
        ai_enabled: int,
        confidence_threshold: float,
    ) -> Camera:
        try:
            with begin_immediate(db):
                device = self.device_repo.get_device_by_id(db, device_id)
                if device is None:
                    raise NotFoundError("Device not found.", code="DEVICE_NOT_FOUND")
                if device.device_type != "camera":
                    raise ConflictError(
                        "Camera configuration can only attach to device_type='camera'.",
                        code="DEVICE_NOT_CAMERA",
                    )
                if self.device_repo.get_camera_by_device_id(db, device_id) is not None:
                    raise ConflictError("Device already has a camera configuration.", code="CAMERA_EXISTS")

                cam = Camera(
                    device_id=device_id,
                    stream_url=stream_url.strip(),
                    resolution=resolution.strip(),
                    fps=fps,
                    ai_enabled=ai_enabled,
                    confidence_threshold=confidence_threshold,
                )
                self.device_repo.add_camera(db, cam)
                self.audit.record(
                    db,
                    actor_account_id=admin_account_id,
                    actor_role="admin",
                    action="CAMERA_CREATED",
                    entity_type="camera",
                    entity_id=cam.id,
                    after={"device_id": device_id, "resolution": cam.resolution, "fps": fps},
                )
                db.refresh(cam)
                return cam
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def admin_update_camera(
        self,
        db: Session,
        *,
        admin_account_id: int,
        camera_id: int,
        stream_url: str | None = None,
        resolution: str | None = None,
        fps: int | None = None,
        ai_enabled: int | None = None,
        confidence_threshold: float | None = None,
    ) -> Camera:
        try:
            with begin_immediate(db):
                cam = self.device_repo.get_camera_by_id(db, camera_id)
                if cam is None:
                    raise NotFoundError("Camera configuration not found.", code="CAMERA_NOT_FOUND")
                if stream_url is not None:
                    cam.stream_url = stream_url.strip()
                if resolution is not None:
                    cam.resolution = resolution.strip()
                if fps is not None:
                    cam.fps = fps
                if ai_enabled is not None:
                    cam.ai_enabled = ai_enabled
                if confidence_threshold is not None:
                    cam.confidence_threshold = confidence_threshold
                db.flush()

                self.audit.record(
                    db,
                    actor_account_id=admin_account_id,
                    actor_role="admin",
                    action="CAMERA_UPDATED",
                    entity_type="camera",
                    entity_id=cam.id,
                    after={"resolution": cam.resolution, "fps": cam.fps, "ai_enabled": cam.ai_enabled},
                )
                db.refresh(cam)
                return cam
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def record_heartbeat(
        self,
        db: Session,
        *,
        device_id: int,
        status: str = "online",
        firmware_version: str | None = None,
    ) -> Device:
        with begin_immediate(db):
            device = self.device_repo.get_device_by_id(db, device_id)
            if device is None:
                raise NotFoundError("Device not found.", code="DEVICE_NOT_FOUND")
            device.status = status
            device.last_heartbeat_at = utc_now()
            if firmware_version is not None:
                device.firmware_version = firmware_version.strip() or None
            db.flush()
            db.refresh(device)
            return device
