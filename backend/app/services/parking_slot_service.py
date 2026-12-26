"""Parking zones, slots, 2D floor maps, capacity summaries, and slot allocation service."""

from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import begin_immediate
from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnprocessableError,
    map_integrity_error,
)
from app.core.storage import normalize_relative_path
from app.core.types import utc_now
from app.models.parking import ParkingMap, ParkingMapElement, ParkingSlot, ParkingZone
from app.repositories.operations_repo import BookingRepository, SessionRepository
from app.repositories.parking_repo import ParkingRepository
from app.repositories.vehicle_repo import VehicleRepository
from app.schemas.parking import MapElementInput
from app.services.audit_log_service import AuditLogService
from app.services.vehicle_service import normalize_plate


class ParkingSlotService:
    """Manages parking zones, slots, 2D maps, Guest summaries, and walk-in allocation."""

    def __init__(
        self,
        repo: ParkingRepository | None = None,
        booking_repo: BookingRepository | None = None,
        session_repo: SessionRepository | None = None,
        audit: AuditLogService | None = None,
    ) -> None:
        self.repo = repo or ParkingRepository()
        self.booking_repo = booking_repo or BookingRepository()
        self.session_repo = session_repo or SessionRepository()
        self.audit = audit or AuditLogService()

    def get_public_zones_summary(self, db: Session) -> list[dict[str, object]]:
        """Aggregate slot counts per active zone (never exposes individual slots or plates)."""
        return self.repo.get_zone_capacity_summaries(db)

    def list_slots(
        self,
        db: Session,
        *,
        zone_id: int | None = None,
        status: str | None = None,
    ) -> list[ParkingSlot]:
        return self.repo.list_slots(db, zone_id=zone_id, status=status, active_only=True)

    def _with_elements(
        self,
        db: Session,
        maps: list[ParkingMap],
    ) -> list[tuple[ParkingMap, list[ParkingMapElement]]]:
        return [(pmap, self.repo.list_map_elements(db, pmap.id)) for pmap in maps]

    def get_active_maps(
        self,
        db: Session,
        *,
        floor: str | None = None,
    ) -> list[tuple[ParkingMap, list[ParkingMapElement]]]:
        maps = self.repo.list_maps(db, active_only=True, floor=floor)
        return self._with_elements(db, maps)

    def admin_list_maps(self, db: Session) -> list[tuple[ParkingMap, list[ParkingMapElement]]]:
        maps = self.repo.list_maps(db, active_only=False)
        return self._with_elements(db, maps)

    def admin_create_zone(
        self,
        db: Session,
        *,
        admin_account_id: int,
        code: str,
        name: str,
        vehicle_type: str,
        floor: str,
        description: str | None = None,
    ) -> ParkingZone:
        clean_code = code.strip().upper()
        try:
            with begin_immediate(db):
                zone = ParkingZone(
                    code=clean_code,
                    name=name.strip(),
                    vehicle_type=vehicle_type,
                    floor=floor.strip(),
                    description=description.strip() if description and description.strip() else None,
                    is_active=1,
                )
                self.repo.add_zone(db, zone)
                self.audit.record(
                    db,
                    actor_account_id=admin_account_id,
                    actor_role="admin",
                    action="PARKING_ZONE_CREATED",
                    entity_type="parking_zone",
                    entity_id=zone.id,
                    after={"code": zone.code, "vehicle_type": zone.vehicle_type, "floor": zone.floor},
                )
                db.refresh(zone)
                return zone
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def admin_create_slot(
        self,
        db: Session,
        *,
        admin_account_id: int,
        zone_id: int,
        code: str,
        slot_type: str = "standard",
    ) -> ParkingSlot:
        clean_code = code.strip().upper()
        try:
            with begin_immediate(db):
                if self.repo.get_zone_by_id(db, zone_id) is None:
                    raise NotFoundError("Parking zone not found.", code="ZONE_NOT_FOUND")
                slot = ParkingSlot(
                    zone_id=zone_id,
                    code=clean_code,
                    slot_type=slot_type,
                    status="available",
                    is_active=1,
                )
                self.repo.add_slot(db, slot)
                self.audit.record(
                    db,
                    actor_account_id=admin_account_id,
                    actor_role="admin",
                    action="PARKING_SLOT_CREATED",
                    entity_type="parking_slot",
                    entity_id=slot.id,
                    after={"zone_id": zone_id, "code": slot.code, "slot_type": slot_type},
                )
                db.refresh(slot)
                return slot
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def admin_update_slot_status(
        self,
        db: Session,
        *,
        admin_account_id: int,
        slot_id: int,
        new_status: str,
        reason: str = "Admin updated slot status",
    ) -> ParkingSlot:
        """Allow Admin to switch an unoccupied slot between available, blocked, and maintenance."""
        if new_status not in ("available", "blocked", "maintenance"):
            raise UnprocessableError(
                "Trạng thái ô đỗ Admin được phép đặt chỉ gồm: available, blocked, maintenance.",
                code="INVALID_SLOT_STATUS",
            )
        with begin_immediate(db):
            slot = self.repo.get_slot_by_id(db, slot_id)
            if slot is None:
                raise NotFoundError("Không tìm thấy ô đỗ.", code="SLOT_NOT_FOUND")
            if self.session_repo.has_open_session_for_slot(db, slot.id):
                raise ConflictError(
                    f"Không thể đổi trạng thái ô {slot.code} khi đang có xe gửi.",
                    code="SLOT_OCCUPIED_BY_SESSION",
                )
            old_status = slot.status
            slot.status = new_status
            db.flush()
            self.audit.record(
                db,
                actor_account_id=admin_account_id,
                actor_role="admin",
                action="PARKING_SLOT_STATUS_UPDATED",
                entity_type="parking_slot",
                entity_id=slot.id,
                before={"status": old_status},
                after={"status": new_status},
                reason=reason.strip() or "Admin updated slot status",
            )
            db.refresh(slot)
            return slot

    def _build_map_element_models(
        self,
        db: Session,
        elements: list[MapElementInput],
    ) -> list[ParkingMapElement]:
        models: list[ParkingMapElement] = []
        for el in elements:
            if el.element_type == "slot" and el.slot_id is None:
                raise UnprocessableError(
                    "slot_id is required when element_type is 'slot'.",
                    code="INVALID_MAP_ELEMENT",
                )
            if el.element_type != "slot" and el.slot_id is not None:
                raise UnprocessableError(
                    "slot_id must be NULL when element_type is not 'slot'.",
                    code="INVALID_MAP_ELEMENT",
                )
            if el.slot_id is not None and self.repo.get_slot_by_id(db, el.slot_id) is None:
                raise NotFoundError(f"Slot {el.slot_id} not found.", code="SLOT_NOT_FOUND")
            models.append(
                ParkingMapElement(
                    slot_id=el.slot_id,
                    element_type=el.element_type,
                    label=el.label.strip() if el.label else None,
                    x=el.x,
                    y=el.y,
                    width=el.width,
                    height=el.height,
                    rotation_deg=el.rotation_deg,
                    metadata_json=el.metadata_json,
                )
            )
        return models

    def admin_create_map(
        self,
        db: Session,
        *,
        admin_account_id: int,
        name: str,
        floor: str,
        width_px: int,
        height_px: int,
        background_image_path: str | None,
        is_active: int,
        elements: list[MapElementInput],
    ) -> tuple[ParkingMap, list[ParkingMapElement]]:
        clean_bg = (
            normalize_relative_path(background_image_path)
            if background_image_path and background_image_path.strip()
            else None
        )
        try:
            with begin_immediate(db):
                pmap = ParkingMap(
                    name=name.strip(),
                    floor=floor.strip(),
                    width_px=width_px,
                    height_px=height_px,
                    background_image_path=clean_bg,
                    version=1,
                    is_active=is_active,
                    created_by_account_id=admin_account_id,
                )
                self.repo.add_map(db, pmap)
                el_models = self._build_map_element_models(db, elements)
                self.repo.replace_map_elements(db, pmap.id, el_models)

                self.audit.record(
                    db,
                    actor_account_id=admin_account_id,
                    actor_role="admin",
                    action="PARKING_MAP_CREATED",
                    entity_type="parking_map",
                    entity_id=pmap.id,
                    after={"name": pmap.name, "floor": pmap.floor, "is_active": is_active, "elements": len(el_models)},
                )
                saved_elements = self.repo.list_map_elements(db, pmap.id)
                db.refresh(pmap)
                return pmap, saved_elements
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def admin_update_map(
        self,
        db: Session,
        *,
        admin_account_id: int,
        map_id: int,
        name: str | None = None,
        width_px: int | None = None,
        height_px: int | None = None,
        background_image_path: str | None = None,
        is_active: int | None = None,
        elements: list[MapElementInput] | None = None,
    ) -> tuple[ParkingMap, list[ParkingMapElement]]:
        try:
            with begin_immediate(db):
                pmap = self.repo.get_map_by_id(db, map_id)
                if pmap is None:
                    raise NotFoundError("Parking map not found.", code="MAP_NOT_FOUND")
                if name is not None:
                    pmap.name = name.strip()
                if width_px is not None:
                    pmap.width_px = width_px
                if height_px is not None:
                    pmap.height_px = height_px
                if background_image_path is not None:
                    pmap.background_image_path = (
                        normalize_relative_path(background_image_path)
                        if background_image_path.strip()
                        else None
                    )
                if is_active is not None:
                    pmap.is_active = is_active
                pmap.version += 1
                db.flush()

                if elements is not None:
                    el_models = self._build_map_element_models(db, elements)
                    self.repo.replace_map_elements(db, pmap.id, el_models)

                self.audit.record(
                    db,
                    actor_account_id=admin_account_id,
                    actor_role="admin",
                    action="PARKING_MAP_UPDATED",
                    entity_type="parking_map",
                    entity_id=pmap.id,
                    after={"version": pmap.version, "is_active": pmap.is_active},
                )
                saved_elements = self.repo.list_map_elements(db, pmap.id)
                db.refresh(pmap)
                return pmap, saved_elements
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def allocate_slot_for_walkin(
        self,
        db: Session,
        *,
        vehicle_type: str,
        zone_id: int | None = None,
        now: datetime | None = None,
    ) -> ParkingSlot:
        """Select a free active slot inside the caller's BEGIN IMMEDIATE transaction."""
        check_at = (
            now.astimezone(timezone.utc) if now is not None and now.tzinfo is not None else (now.replace(tzinfo=timezone.utc) if now is not None else utc_now())
        )
        lookahead_end = check_at + timedelta(minutes=30)

        candidates = self.repo.find_allocatable_slots(
            db,
            vehicle_type=vehicle_type,
            zone_id=zone_id,
        )
        for slot in candidates:
            if self.session_repo.has_open_session_for_slot(db, slot.id):
                continue
            if self.booking_repo.has_active_booking_in_window(db, slot.id, check_at, lookahead_end):
                continue
            return slot

        raise ConflictError(
            f"Parking lot is full for vehicle_type={vehicle_type!r}.",
            code="NO_AVAILABLE_SLOT",
        )

    def find_car_by_plate(
        self,
        db: Session,
        *,
        plate_number: str | None,
        actor_account_id: int,
        actor_role: str,
    ) -> dict[str, object]:
        """Locate an active parked vehicle by plate (Users may only locate their own registered vehicle)."""
        vehicle_repo = VehicleRepository()

        target_vehicle = None
        if plate_number and plate_number.strip():
            clean_plate = normalize_plate(plate_number)
            target_vehicle = vehicle_repo.get_active_by_plate(db, clean_plate)
            if target_vehicle is None:
                return {
                    "found": False,
                    "plate_number": clean_plate,
                    "message": f"Không tìm thấy xe biển số {clean_plate} đang gửi trong bãi.",
                }
            if actor_role == "user" and target_vehicle.account_id != actor_account_id:
                raise ForbiddenError(
                    "Bạn chỉ có thể tra cứu vị trí phương tiện đã đăng ký của chính tài khoản mình.",
                    code="FORBIDDEN",
                )
        else:
            target_vehicle = vehicle_repo.get_active_by_account(db, actor_account_id)
            if target_vehicle is None:
                return {
                    "found": False,
                    "plate_number": "",
                    "message": "Tài khoản chưa đăng ký phương tiện nào.",
                }

        open_session = self.session_repo.get_open_by_vehicle(db, target_vehicle.id)
        if open_session is None:
            return {
                "found": False,
                "plate_number": target_vehicle.plate_number,
                "vehicle_type": target_vehicle.vehicle_type,
                "message": f"Xe {target_vehicle.plate_number} hiện chưa vào bãi.",
            }

        slot = self.repo.get_slot_by_id(db, open_session.slot_id)
        zone = self.repo.get_zone_by_id(db, slot.zone_id) if slot is not None else None
        return {
            "found": True,
            "plate_number": open_session.entry_plate_number,
            "session_id": open_session.id,
            "session_code": open_session.session_code,
            "session_status": open_session.status,
            "check_in_at": open_session.check_in_at,
            "estimated_fee_vnd": open_session.estimated_fee_vnd,
            "slot_id": slot.id if slot else open_session.slot_id,
            "slot_code": slot.code if slot else None,
            "zone_id": zone.id if zone else (slot.zone_id if slot else None),
            "zone_code": zone.code if zone else None,
            "zone_name": zone.name if zone else None,
            "floor": zone.floor if zone else None,
            "vehicle_type": target_vehicle.vehicle_type,
            "message": (
                f"Xe {open_session.entry_plate_number} đang đỗ tại ô {slot.code} — {zone.name} (Tầng {zone.floor})."
                if slot and zone
                else f"Xe {open_session.entry_plate_number} đang gửi trong bãi."
            ),
        }

    def update_my_parked_slot(
        self,
        db: Session,
        *,
        account_id: int,
        slot_id: int,
        now: datetime | None = None,
    ) -> dict[str, object]:
        """Allow a parked User to save/update their actual physical slot atomically inside BEGIN IMMEDIATE."""
        vehicle_repo = VehicleRepository()
        check_at = (
            now.astimezone(timezone.utc)
            if now is not None and now.tzinfo is not None
            else (now.replace(tzinfo=timezone.utc) if now is not None else utc_now())
        )
        lookahead_end = check_at + timedelta(minutes=30)

        try:
            with begin_immediate(db):
                vehicle = vehicle_repo.get_active_by_account(db, account_id)
                if vehicle is None:
                    raise NotFoundError("Bạn chưa đăng ký phương tiện nào.", code="VEHICLE_NOT_FOUND")

                open_session = self.session_repo.get_open_by_vehicle(db, vehicle.id)
                if open_session is None:
                    raise NotFoundError(
                        "Xe của bạn hiện chưa có lượt gửi đang hoạt động trong bãi.",
                        code="NO_OPEN_SESSION",
                    )

                new_slot = self.repo.get_slot_by_id(db, slot_id)
                if new_slot is None or new_slot.is_active != 1:
                    raise NotFoundError("Không tìm thấy ô đỗ hợp lệ.", code="SLOT_NOT_FOUND")

                new_zone = self.repo.get_zone_by_id(db, new_slot.zone_id)
                if new_zone is None or new_zone.is_active != 1:
                    raise NotFoundError("Khu vực đỗ xe không hoạt động.", code="ZONE_NOT_FOUND")
                if new_zone.vehicle_type != vehicle.vehicle_type:
                    raise UnprocessableError(
                        f"Ô {new_slot.code} thuộc khu {new_zone.name} không phù hợp loại xe của bạn.",
                        code="SLOT_VEHICLE_TYPE_MISMATCH",
                    )

                if open_session.slot_id != new_slot.id:
                    if open_session.booking_id is not None:
                        raise ConflictError(
                            "Phiên gửi gắn với đặt chỗ trước cố định không thể đổi sang ô khác.",
                            code="BOOKING_SLOT_LOCKED",
                        )
                    if new_slot.status != "available" or self.session_repo.has_open_session_for_slot(db, new_slot.id):
                        raise ConflictError(
                            f"Ô {new_slot.code} hiện không trống để lưu vị trí.",
                            code="SLOT_NOT_AVAILABLE",
                        )
                    if self.booking_repo.has_active_booking_in_window(db, new_slot.id, check_at, lookahead_end):
                        raise ConflictError(
                            f"Ô {new_slot.code} đã có lịch đặt trước trong khung giờ hiện tại.",
                            code="SLOT_RESERVED_BY_BOOKING",
                        )

                    old_slot = self.repo.get_slot_by_id(db, open_session.slot_id)
                    old_code = old_slot.code if old_slot else None
                    if old_slot is not None and old_slot.status == "occupied":
                        old_slot.status = "available"
                    new_slot.status = "occupied"
                    open_session.slot_id = new_slot.id
                    db.flush()

                    self.audit.record(
                        db,
                        actor_account_id=account_id,
                        actor_role="user",
                        action="USER_UPDATED_PARKED_SLOT",
                        entity_type="parking_session",
                        entity_id=open_session.id,
                        before={"slot_id": old_slot.id if old_slot else None, "slot_code": old_code},
                        after={"slot_id": new_slot.id, "slot_code": new_slot.code},
                        reason="User updated parked slot location",
                    )

                db.refresh(open_session)
                return {
                    "found": True,
                    "plate_number": open_session.entry_plate_number,
                    "session_id": open_session.id,
                    "session_code": open_session.session_code,
                    "session_status": open_session.status,
                    "check_in_at": open_session.check_in_at,
                    "estimated_fee_vnd": open_session.estimated_fee_vnd,
                    "slot_id": new_slot.id,
                    "slot_code": new_slot.code,
                    "zone_id": new_zone.id,
                    "zone_code": new_zone.code,
                    "zone_name": new_zone.name,
                    "floor": new_zone.floor,
                    "vehicle_type": vehicle.vehicle_type,
                    "message": f"Đã lưu vị trí xe {open_session.entry_plate_number} tại ô {new_slot.code} — {new_zone.name} (Tầng {new_zone.floor}).",
                }
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc
