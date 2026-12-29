"""Parking session lifecycle service (pricing snapshot, estimated quote, sensor checkout)."""

from datetime import datetime, timezone
import json
from uuid import uuid4

from sqlalchemy import select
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
from app.models.billing import Payment
from app.models.operations import ParkingSession
from app.repositories.operations_repo import BookingRepository, SessionRepository
from app.repositories.parking_repo import ParkingRepository
from app.repositories.vehicle_repo import VehicleRepository
from app.services.audit_log_service import AuditLogService
from app.services.pricing_service import PricingService


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class ParkingSessionService:
    """Manages session check-in snapshots, interim estimated quotes, and sensor-confirmed checkout."""

    def __init__(
        self,
        session_repo: SessionRepository | None = None,
        booking_repo: BookingRepository | None = None,
        parking_repo: ParkingRepository | None = None,
        vehicle_repo: VehicleRepository | None = None,
        pricing_service: PricingService | None = None,
        audit: AuditLogService | None = None,
    ) -> None:
        self.session_repo = session_repo or SessionRepository()
        self.booking_repo = booking_repo or BookingRepository()
        self.parking_repo = parking_repo or ParkingRepository()
        self.vehicle_repo = vehicle_repo or VehicleRepository()
        self.pricing = pricing_service or PricingService()
        self.audit = audit or AuditLogService()

    def check_in_confirmed_in_tx(
        self,
        db: Session,
        *,
        vehicle_id: int,
        slot_id: int,
        entry_plate_number: str,
        check_in_at: datetime | None = None,
        booking_id: int | None = None,
        entry_image_path: str | None = None,
        operator_account_id: int | None = None,
    ) -> ParkingSession:
        """Create ParkingSession & mark slot occupied inside caller's BEGIN IMMEDIATE transaction."""
        in_utc = _as_utc(check_in_at).replace(microsecond=0) if check_in_at is not None else utc_now()

        vehicle = self.vehicle_repo.get_by_id(db, vehicle_id)
        if vehicle is None or vehicle.is_active != 1:
            raise NotFoundError("Active vehicle not found.", code="VEHICLE_NOT_FOUND")
        if self.session_repo.has_open_session_for_vehicle(db, vehicle.id):
            raise ConflictError(
                "Vehicle already has an open parking session.",
                code="VEHICLE_ALREADY_IN_PARKING",
            )

        slot = self.parking_repo.get_slot_by_id(db, slot_id)
        if slot is None or slot.is_active != 1:
            raise NotFoundError("Active parking slot not found.", code="SLOT_NOT_FOUND")
        if self.session_repo.has_open_session_for_slot(db, slot.id) or slot.status in ("occupied", "blocked", "maintenance"):
            raise ConflictError(
                f"Slot {slot.code} is not available for check-in.",
                code="SLOT_NOT_AVAILABLE",
            )

        if booking_id is not None:
            booking = self.booking_repo.get_by_id(db, booking_id)
            if booking is None:
                raise NotFoundError("Booking not found.", code="BOOKING_NOT_FOUND")
            if booking.vehicle_id != vehicle.id or booking.slot_id != slot.id:
                raise ConflictError(
                    "Booking does not match vehicle_id and slot_id.",
                    code="BOOKING_MISMATCH",
                )
            if booking.status not in ("pending", "confirmed"):
                raise ConflictError(
                    f"Booking in status {booking.status!r} cannot be checked in.",
                    code="BOOKING_INVALID_STATUS",
                )
            booking.status = "checked_in"

        pricing = self.pricing.resolve_effective_pricing(
            db,
            vehicle_type=vehicle.vehicle_type,
            zone_id=slot.zone_id,
            at_time=in_utc,
        )
        snapshot_payload = {
            "pricing_config_id": pricing.id,
            "name": pricing.name,
            "vehicle_type": pricing.vehicle_type,
            "zone_id": pricing.zone_id,
            "base_minutes": pricing.base_minutes,
            "base_fee_vnd": pricing.base_fee_vnd,
            "extra_unit_minutes": pricing.extra_unit_minutes,
            "extra_unit_fee_vnd": pricing.extra_unit_fee_vnd,
            "grace_period_minutes": pricing.grace_period_minutes,
        }

        slot.status = "occupied"
        session = ParkingSession(
            session_code=f"SES-{uuid4().hex[:10].upper()}",
            vehicle_id=vehicle.id,
            account_id=vehicle.account_id,
            booking_id=booking_id,
            slot_id=slot.id,
            pricing_config_id=pricing.id,
            snapshot_pricing_name=pricing.name,
            snapshot_base_minutes=pricing.base_minutes,
            snapshot_base_fee_vnd=pricing.base_fee_vnd,
            snapshot_extra_unit_minutes=pricing.extra_unit_minutes,
            snapshot_extra_unit_fee_vnd=pricing.extra_unit_fee_vnd,
            snapshot_minimum_fee_vnd=pricing.minimum_fee_vnd,
            snapshot_daily_max_fee_vnd=pricing.daily_max_fee_vnd,
            snapshot_overnight_fee_vnd=pricing.overnight_fee_vnd,
            snapshot_pricing_json=json.dumps(snapshot_payload, ensure_ascii=False),
            entry_plate_number=entry_plate_number,
            entry_image_path=entry_image_path,
            check_in_at=in_utc,
            estimated_fee_vnd=0,
            status="active",
            created_by_operator_id=operator_account_id,
        )
        self.session_repo.add(db, session)
        self.audit.record(
            db,
            actor_account_id=operator_account_id,
            actor_role="operator" if operator_account_id else "system",
            action="SESSION_CHECKED_IN",
            entity_type="parking_session",
            entity_id=session.id,
            after={
                "session_code": session.session_code,
                "vehicle_id": vehicle.id,
                "slot_id": slot.id,
                "pricing_config_id": pricing.id,
            },
        )
        return session

    def calculate_session_fee(self, session: ParkingSession, at_time: datetime) -> int:
        return self.pricing.calculate_fee(
            base_minutes=session.snapshot_base_minutes,
            base_fee_vnd=session.snapshot_base_fee_vnd,
            extra_unit_minutes=session.snapshot_extra_unit_minutes,
            extra_unit_fee_vnd=session.snapshot_extra_unit_fee_vnd,
            check_in_at=session.check_in_at,
            end_at=at_time,
        )

    def list_my_sessions(self, db: Session, account_id: int) -> list[ParkingSession]:
        return self.session_repo.list_by_account(db, account_id)

    def quote_and_refresh_estimated_fee(
        self,
        db: Session,
        *,
        session_id: int,
        actor_account_id: int,
        actor_role: str,
        at_time: datetime | None = None,
    ) -> dict[str, object]:
        quote_at = _as_utc(at_time).replace(microsecond=0) if at_time is not None else utc_now()
        try:
            with begin_immediate(db):
                session = self.session_repo.get_by_id(db, session_id)
                if session is None:
                    raise NotFoundError("Parking session not found.", code="SESSION_NOT_FOUND")
                if actor_role == "user" and session.account_id != actor_account_id:
                    raise ForbiddenError("Cannot view another user's parking session.", code="FORBIDDEN")

                paid_sum = self.session_repo.get_paid_sum(db, session.id)
                if session.status == "active":
                    computed = self.calculate_session_fee(session, quote_at)
                    new_est = max(session.estimated_fee_vnd, computed, paid_sum)
                    session.estimated_fee_vnd = new_est
                    db.flush()
                    target_fee = new_est
                elif session.status == "paid_waiting_exit":
                    computed = self.calculate_session_fee(session, quote_at)
                    target_fee = max(session.estimated_fee_vnd, computed)
                else:
                    target_fee = (
                        session.final_fee_vnd
                        if session.final_fee_vnd is not None
                        else session.estimated_fee_vnd
                    )

                remaining = max(0, target_fee - paid_sum)
                return {
                    "session_id": session.id,
                    "session_code": session.session_code,
                    "status": session.status,
                    "check_in_at": session.check_in_at,
                    "quoted_at": quote_at,
                    "estimated_fee_vnd": session.estimated_fee_vnd,
                    "final_fee_vnd": session.final_fee_vnd,
                    "paid_sum_vnd": paid_sum,
                    "remaining_vnd": remaining,
                }
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def check_out_confirmed_in_tx(
        self,
        db: Session,
        *,
        session_id: int,
        check_out_at: datetime | None = None,
        exit_image_path: str | None = None,
        operator_account_id: int | None = None,
    ) -> ParkingSession:
        """Finalize session fee and release slot ONLY upon exit sensor confirmation."""
        out_utc = _as_utc(check_out_at).replace(microsecond=0) if check_out_at is not None else utc_now()
        session = self.session_repo.get_by_id(db, session_id)
        if session is None:
            raise NotFoundError("Parking session not found.", code="SESSION_NOT_FOUND")
        if session.status not in ("active", "paid_waiting_exit"):
            raise ConflictError(
                f"Session in status {session.status!r} cannot be checked out.",
                code="SESSION_NOT_ACTIVE",
            )
        if session.check_out_at is not None:
            raise ConflictError("Session has already checked out.", code="SESSION_ALREADY_CHECKED_OUT")

        check_in_utc = _as_utc(session.check_in_at)
        if out_utc < check_in_utc:
            raise BadRequestError("check_out_at cannot be earlier than check_in_at.", code="INVALID_CHECKOUT_TIME")

        computed_final = self.calculate_session_fee(session, out_utc)
        paid_sum = self.session_repo.get_paid_sum(db, session.id)

        # Honor 15-minute exit grace window after prepayment so bracket boundary jumps
        # while driving to the exit gate do not turn a prepaid session into exited_unpaid.
        if session.status == "paid_waiting_exit" and paid_sum >= session.estimated_fee_vnd and computed_final > paid_sum:
            latest_paid = db.scalar(
                select(Payment)
                .where(Payment.session_id == session.id, Payment.status == "paid")
                .order_by(Payment.paid_at.desc(), Payment.id.desc())
                .limit(1)
            )
            if latest_paid is not None and latest_paid.paid_at is not None:
                paid_at_utc = _as_utc(latest_paid.paid_at)
                if 0 <= (out_utc - paid_at_utc).total_seconds() <= 15 * 60:
                    computed_final = paid_sum

        old_status = session.status
        session.check_out_at = out_utc
        if exit_image_path is not None:
            session.exit_image_path = exit_image_path
        session.closed_by_operator_id = operator_account_id

        if computed_final < paid_sum:
            # Trigger trg_sessions_fee_floor_upd prevents final_fee_vnd < paid_sum until refunded.
            session.final_fee_vnd = paid_sum
            session.status = "disputed"
            audit_reason = f"Overpaid: computed_final={computed_final} < paid_sum={paid_sum}; refund review needed"
        elif paid_sum == computed_final:
            session.final_fee_vnd = computed_final
            session.status = "completed"
            audit_reason = None
        else:
            session.final_fee_vnd = computed_final
            session.status = "exited_unpaid"
            audit_reason = f"Unpaid balance remaining: {computed_final - paid_sum} VND"

        # Release physical slot ONLY here after exit sensor confirmation.
        slot = self.parking_repo.get_slot_by_id(db, session.slot_id)
        if slot is not None and slot.status == "occupied":
            slot.status = "available"

        db.flush()
        self.audit.record(
            db,
            actor_account_id=operator_account_id,
            actor_role="operator" if operator_account_id else "system",
            action="SESSION_CHECKED_OUT",
            entity_type="parking_session",
            entity_id=session.id,
            before={"status": old_status},
            after={
                "status": session.status,
                "final_fee_vnd": session.final_fee_vnd,
                "paid_sum_vnd": paid_sum,
            },
            reason=audit_reason,
        )
        return session

    def operator_override_exited_unpaid(
        self,
        db: Session,
        *,
        session_id: int,
        actor_account_id: int,
        actor_role: str,
        reason: str,
    ) -> ParkingSession:
        clean_reason = reason.strip()
        if len(clean_reason) < 3:
            raise BadRequestError("Reason is required (>= 3 chars).", code="REASON_REQUIRED")
        with begin_immediate(db):
            session = self.session_repo.get_by_id(db, session_id)
            if session is None:
                raise NotFoundError("Parking session not found.", code="SESSION_NOT_FOUND")
            if session.status != "exited_unpaid":
                raise ConflictError("Override applies only to exited_unpaid sessions.", code="INVALID_STATUS")
            self.audit.record(
                db,
                actor_account_id=actor_account_id,
                actor_role=actor_role,
                action="EXITED_UNPAID_SESSION_OVERRIDE",
                entity_type="parking_session",
                entity_id=session.id,
                before={"status": session.status},
                after={"status": session.status, "override_logged": True},
                reason=clean_reason,
            )
            db.refresh(session)
            return session

    def list_sessions_for_operator(
        self,
        db: Session,
        *,
        status_filter: str = "open",
        limit: int = 100,
    ) -> list[ParkingSession]:
        allowed = {"open", "active", "paid_waiting_exit", "exited_unpaid", "completed", "cancelled", "all"}
        if status_filter not in allowed:
            raise BadRequestError(
                f"Invalid session status filter {status_filter!r}.",
                code="INVALID_STATUS_FILTER",
            )
        return self.session_repo.list_for_operator(db, status_filter=status_filter, limit=limit)
