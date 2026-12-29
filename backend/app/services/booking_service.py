"""Booking creation, cancellation, and 15-minute grace-period expiry service."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import begin_immediate
from app.core.exceptions import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    map_integrity_error,
)
from app.core.types import utc_now
from app.models.operations import Booking
from app.repositories.operations_repo import BookingRepository, SessionRepository
from app.repositories.parking_repo import ParkingRepository
from app.repositories.vehicle_repo import VehicleRepository
from app.services.audit_log_service import AuditLogService
from app.services.notification_service import NotificationService


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class BookingService:
    """Manages time-window slot reservations for registered user vehicles."""

    GRACE_PERIOD_MINUTES = 15
    PAST_TOLERANCE_MINUTES = 5
    IMMEDIATE_RESERVE_WINDOW_MINUTES = 30

    def __init__(
        self,
        booking_repo: BookingRepository | None = None,
        vehicle_repo: VehicleRepository | None = None,
        parking_repo: ParkingRepository | None = None,
        session_repo: SessionRepository | None = None,
        audit: AuditLogService | None = None,
        notifications: NotificationService | None = None,
    ) -> None:
        self.booking_repo = booking_repo or BookingRepository()
        self.vehicle_repo = vehicle_repo or VehicleRepository()
        self.parking_repo = parking_repo or ParkingRepository()
        self.session_repo = session_repo or SessionRepository()
        self.audit = audit or AuditLogService()
        self.notifications = notifications or NotificationService()

    def create_booking(
        self,
        db: Session,
        *,
        account_id: int,
        vehicle_id: int,
        slot_id: int,
        reserved_start_at: datetime,
        reserved_end_at: datetime,
    ) -> Booking:
        start_utc = _as_utc(reserved_start_at).replace(microsecond=0)
        end_utc = _as_utc(reserved_end_at).replace(microsecond=0)
        now_dt = utc_now()
        if end_utc <= start_utc:
            raise BadRequestError(
                "reserved_end_at must be strictly after reserved_start_at.",
                code="INVALID_BOOKING_WINDOW",
            )
        if start_utc < now_dt - timedelta(minutes=self.PAST_TOLERANCE_MINUTES):
            raise BadRequestError(
                "reserved_start_at cannot be more than 5 minutes in the past.",
                code="BOOKING_START_IN_PAST",
            )

        try:
            with begin_immediate(db):
                vehicle = self.vehicle_repo.get_by_id(db, vehicle_id)
                if vehicle is None or vehicle.is_active != 1:
                    raise NotFoundError("Active vehicle not found.", code="VEHICLE_NOT_FOUND")
                if vehicle.account_id is None:
                    raise ForbiddenError(
                        "Walk-in guest vehicles cannot create bookings.",
                        code="WALKIN_BOOKING_FORBIDDEN",
                    )
                if vehicle.account_id != account_id:
                    raise ForbiddenError(
                        "Cannot create booking using another user's vehicle.",
                        code="VEHICLE_NOT_OWNED",
                    )

                slot = self.parking_repo.get_slot_by_id(db, slot_id)
                if slot is None or slot.is_active != 1:
                    raise NotFoundError("Active parking slot not found.", code="SLOT_NOT_FOUND")
                if slot.status in ("occupied", "blocked", "maintenance"):
                    raise ConflictError(
                        f"Parking slot is currently {slot.status} and cannot be booked.",
                        code="SLOT_NOT_BOOKABLE",
                    )

                zone = self.parking_repo.get_zone_by_id(db, slot.zone_id)
                if zone is None or zone.is_active != 1:
                    raise ConflictError("Parking zone is inactive.", code="ZONE_INACTIVE")
                if zone.vehicle_type != vehicle.vehicle_type:
                    raise ConflictError(
                        "Vehicle type does not match the selected parking slot zone.",
                        code="VEHICLE_TYPE_MISMATCH",
                    )

                if self.session_repo.has_open_session_for_slot(db, slot.id):
                    raise ConflictError(
                        "Parking slot currently has an active parking session.",
                        code="SLOT_OCCUPIED_BY_SESSION",
                    )

                grace_expires_at = start_utc + timedelta(minutes=self.GRACE_PERIOD_MINUTES)
                booking = Booking(
                    booking_code=f"BK-{uuid4().hex[:10].upper()}",
                    account_id=account_id,
                    vehicle_id=vehicle.id,
                    slot_id=slot.id,
                    reserved_start_at=start_utc,
                    reserved_end_at=end_utc,
                    grace_expires_at=grace_expires_at,
                    status="confirmed",
                )
                self.booking_repo.add(db, booking)
                if (
                    slot.status == "available"
                    and start_utc <= now_dt + timedelta(minutes=self.IMMEDIATE_RESERVE_WINDOW_MINUTES)
                ):
                    slot.status = "reserved"

                self.audit.record(
                    db,
                    actor_account_id=account_id,
                    actor_role="user",
                    action="BOOKING_CREATED",
                    entity_type="booking",
                    entity_id=booking.id,
                    after={
                        "booking_code": booking.booking_code,
                        "vehicle_id": vehicle.id,
                        "slot_id": slot.id,
                        "status": booking.status,
                    },
                )
                self.notifications.notify(
                    db,
                    account_id=account_id,
                    category="booking",
                    title="Đặt chỗ thành công",
                    message=f"Mã đặt chỗ {booking.booking_code} tại ô {slot.code} đã được xác nhận.",
                    reference_type="booking",
                    reference_id=booking.id,
                )
                db.refresh(booking)
                return booking
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def list_my_bookings(self, db: Session, account_id: int) -> list[Booking]:
        return self.booking_repo.list_by_account(db, account_id)

    def cancel_booking(
        self,
        db: Session,
        *,
        booking_id: int,
        actor_account_id: int,
        actor_role: str,
        reason: str | None = None,
    ) -> Booking:
        try:
            with begin_immediate(db):
                booking = self.booking_repo.get_by_id(db, booking_id)
                if booking is None:
                    raise NotFoundError("Booking not found.", code="BOOKING_NOT_FOUND")
                if booking.account_id != actor_account_id and actor_role != "admin":
                    raise ForbiddenError("Cannot cancel another user's booking.", code="FORBIDDEN")
                if booking.status not in ("pending", "confirmed"):
                    raise ConflictError(
                        f"Booking in status {booking.status!r} cannot be cancelled.",
                        code="BOOKING_NOT_CANCELLABLE",
                    )

                now = utc_now()
                booking.status = "cancelled"
                booking.cancelled_at = now
                booking.cancel_reason = reason.strip() if reason and reason.strip() else None

                slot = self.parking_repo.get_slot_by_id(db, booking.slot_id)
                if (
                    slot is not None
                    and slot.status == "reserved"
                    and not self.session_repo.has_open_session_for_slot(db, slot.id)
                    and not self.booking_repo.has_any_active_booking_for_slot(
                        db,
                        slot.id,
                        exclude_booking_id=booking.id,
                    )
                ):
                    slot.status = "available"

                self.audit.record(
                    db,
                    actor_account_id=actor_account_id,
                    actor_role=actor_role,
                    action="BOOKING_CANCELLED",
                    entity_type="booking",
                    entity_id=booking.id,
                    before={"status": "confirmed"},
                    after={"status": "cancelled"},
                    reason=booking.cancel_reason,
                )
                self.notifications.notify(
                    db,
                    account_id=booking.account_id,
                    category="booking",
                    title="Đã hủy đặt chỗ",
                    message=f"Đặt chỗ {booking.booking_code} đã được hủy.",
                    reference_type="booking",
                    reference_id=booking.id,
                )
                db.flush()
                db.refresh(booking)
                return booking
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def expire_overdue_bookings(self, db: Session, *, now: datetime | None = None) -> int:
        """Expire bookings past their 15-minute grace window and notify users."""
        now_dt = _as_utc(now).replace(microsecond=0) if now is not None else utc_now()
        with begin_immediate(db):
            overdue = self.booking_repo.list_overdue_for_expiry(db, now_dt)
            for booking in overdue:
                old_status = booking.status
                booking.status = "expired"
                slot = self.parking_repo.get_slot_by_id(db, booking.slot_id)
                if (
                    slot is not None
                    and slot.status == "reserved"
                    and not self.session_repo.has_open_session_for_slot(db, slot.id)
                    and not self.booking_repo.has_any_active_booking_for_slot(
                        db,
                        slot.id,
                        exclude_booking_id=booking.id,
                    )
                ):
                    slot.status = "available"

                self.audit.record(
                    db,
                    actor_account_id=None,
                    actor_role="system",
                    action="BOOKING_EXPIRED",
                    entity_type="booking",
                    entity_id=booking.id,
                    before={"status": old_status},
                    after={"status": "expired"},
                    reason="Grace period exceeded without check-in",
                )
                self.notifications.notify(
                    db,
                    account_id=booking.account_id,
                    category="booking",
                    title="Đặt chỗ đã hết hạn",
                    message=f"Đặt chỗ {booking.booking_code} đã hết hạn do quá thời gian giữ chỗ.",
                    reference_type="booking",
                    reference_id=booking.id,
                )
            db.flush()
            return len(overdue)
