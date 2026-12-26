"""Walk-in vehicle entry authorization for registered users (no booking) and guest vehicles."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import begin_immediate
from app.core.exceptions import BadRequestError, ConflictError, map_integrity_error
from app.models.vehicles import Vehicle
from app.repositories.operations_repo import BookingRepository, SessionRepository
from app.repositories.parking_repo import ParkingRepository
from app.repositories.vehicle_repo import VehicleRepository
from app.services.audit_log_service import AuditLogService
from app.services.parking_slot_service import ParkingSlotService
from app.services.pricing_service import PricingService
from app.services.vehicle_service import normalize_plate


class WalkInService:
    """Evaluates walk-in gate entry capacity without prematurely confirming occupancy."""

    def __init__(
        self,
        vehicle_repo: VehicleRepository | None = None,
        session_repo: SessionRepository | None = None,
        booking_repo: BookingRepository | None = None,
        parking_repo: ParkingRepository | None = None,
        slot_service: ParkingSlotService | None = None,
        pricing_service: PricingService | None = None,
        audit: AuditLogService | None = None,
    ) -> None:
        self.vehicle_repo = vehicle_repo or VehicleRepository()
        self.session_repo = session_repo or SessionRepository()
        self.booking_repo = booking_repo or BookingRepository()
        self.parking_repo = parking_repo or ParkingRepository()
        self.slot_service = slot_service or ParkingSlotService()
        self.pricing_service = pricing_service or PricingService()
        self.audit = audit or AuditLogService()

    def evaluate_walkin_entry(
        self,
        db: Session,
        *,
        operator_account_id: int,
        operator_role: str,
        plate_number: str,
        vehicle_type: str,
        device_id: int | None = None,
        zone_id: int | None = None,
        operator_verified: bool = False,
        override_unpaid: bool = False,
        override_reason: str | None = None,
    ) -> dict[str, object]:
        clean_plate = normalize_plate(plate_number)
        try:
            with begin_immediate(db):
                vehicle = self.vehicle_repo.get_active_by_plate(db, clean_plate)
                if vehicle is None:
                    vehicle = Vehicle(
                        account_id=None,
                        plate_number=clean_plate,
                        vehicle_type=vehicle_type,
                        is_active=1,
                    )
                    self.vehicle_repo.add(db, vehicle)
                elif vehicle.vehicle_type != vehicle_type:
                    raise ConflictError(
                        "Plate is already active with a different vehicle_type.",
                        code="VEHICLE_TYPE_MISMATCH",
                    )

                if self.session_repo.has_open_session_for_vehicle(db, vehicle.id):
                    raise ConflictError(
                        "Vehicle already has an active or paid_waiting_exit parking session.",
                        code="VEHICLE_ALREADY_IN_PARKING",
                    )

                if self.session_repo.has_unpaid_session_for_vehicle(db, vehicle.id):
                    if not override_unpaid:
                        raise ConflictError(
                            "Vehicle has an unpaid exited session and requires Operator/Admin override.",
                            code="EXITED_UNPAID_BLOCKED",
                        )
                    clean_override_reason = override_reason.strip() if override_reason else ""
                    if len(clean_override_reason) < 3:
                        raise BadRequestError(
                            "override_reason (>= 3 chars) is required to override exited_unpaid debt.",
                            code="OVERRIDE_REASON_REQUIRED",
                        )
                    self.audit.record(
                        db,
                        actor_account_id=operator_account_id,
                        actor_role=operator_role,
                        action="EXITED_UNPAID_OVERRIDE",
                        entity_type="vehicle",
                        entity_id=vehicle.id,
                        after={"plate_number": clean_plate, "device_id": device_id},
                        reason=clean_override_reason,
                    )

                active_booking = self.booking_repo.get_active_booking_for_vehicle(db, vehicle.id)
                allocated_slot = None
                matched_booking_id: int | None = None
                if active_booking is not None:
                    booked_slot = self.parking_repo.get_slot_by_id(db, active_booking.slot_id)
                    if (
                        booked_slot is not None
                        and booked_slot.is_active == 1
                        and booked_slot.status in ("reserved", "available")
                        and not self.session_repo.has_open_session_for_slot(db, booked_slot.id)
                    ):
                        allocated_slot = booked_slot
                        matched_booking_id = active_booking.id

                if allocated_slot is None:
                    allocated_slot = self.slot_service.allocate_slot_for_walkin(
                        db,
                        vehicle_type=vehicle.vehicle_type,
                        zone_id=zone_id,
                    )
                pricing = self.pricing_service.resolve_effective_pricing(
                    db,
                    vehicle_type=vehicle.vehicle_type,
                    zone_id=allocated_slot.zone_id,
                )

                # Slot stays 'available' (or 'reserved' if booked) and ParkingSession is NOT created until gate sensor confirms passage.
                self.audit.record(
                    db,
                    actor_account_id=operator_account_id,
                    actor_role=operator_role,
                    action="WALKIN_ENTRY_AUTHORIZED",
                    entity_type="vehicle",
                    entity_id=vehicle.id,
                    after={
                        "plate_number": clean_plate,
                        "is_walkin_guest": vehicle.account_id is None,
                        "booking_id": matched_booking_id,
                        "allocated_slot_id": allocated_slot.id,
                        "pricing_config_id": pricing.id,
                        "operator_verified": operator_verified,
                        "device_id": device_id,
                    },
                )

                return {
                    "allowed": True,
                    "vehicle_id": vehicle.id,
                    "account_id": vehicle.account_id,
                    "is_walkin_guest": vehicle.account_id is None,
                    "booking_id": matched_booking_id,
                    "allocated_slot_id": allocated_slot.id,
                    "allocated_slot_code": allocated_slot.code,
                    "pricing_config_id": pricing.id,
                    "message": (
                        f"Authorized booked entry for {clean_plate} -> reserved slot {allocated_slot.code}; "
                        "awaiting sensor confirmation."
                        if matched_booking_id is not None
                        else f"Authorized walk-in entry for {clean_plate} -> candidate slot {allocated_slot.code}; "
                        "awaiting sensor confirmation before occupancy."
                    ),
                }
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc
