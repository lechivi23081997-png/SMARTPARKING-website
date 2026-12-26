"""Repositories for bookings and parking_sessions operational lookups."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.billing import Payment
from app.models.operations import Booking, ParkingSession


class BookingRepository:
    """Data access helpers for bookings and grace-period expiry queries."""

    def add(self, db: Session, booking: Booking) -> Booking:
        db.add(booking)
        db.flush()
        return booking

    def get_by_id(self, db: Session, booking_id: int) -> Booking | None:
        return db.get(Booking, booking_id)

    def list_by_account(self, db: Session, account_id: int, *, limit: int = 100) -> list[Booking]:
        return list(
            db.scalars(
                select(Booking)
                .where(Booking.account_id == account_id)
                .order_by(Booking.created_at.desc(), Booking.id.desc())
                .limit(limit)
            )
        )

    def list_all(
        self,
        db: Session,
        *,
        status: str | None = None,
        limit: int = 100,
    ) -> list[Booking]:
        stmt = select(Booking)
        if status is not None:
            stmt = stmt.where(Booking.status == status)
        stmt = stmt.order_by(Booking.created_at.desc(), Booking.id.desc()).limit(limit)
        return list(db.scalars(stmt))

    def has_active_booking_in_window(
        self,
        db: Session,
        slot_id: int,
        window_start: datetime,
        window_end: datetime,
        *,
        exclude_booking_id: int | None = None,
    ) -> bool:
        stmt = select(Booking.id).where(
            Booking.slot_id == slot_id,
            Booking.status.in_(("pending", "confirmed", "checked_in")),
            Booking.reserved_start_at < window_end,
            Booking.reserved_end_at > window_start,
        )
        if exclude_booking_id is not None:
            stmt = stmt.where(Booking.id != exclude_booking_id)
        return db.scalar(stmt.limit(1)) is not None

    def has_any_active_booking_for_slot(
        self,
        db: Session,
        slot_id: int,
        *,
        exclude_booking_id: int | None = None,
    ) -> bool:
        stmt = select(Booking.id).where(
            Booking.slot_id == slot_id,
            Booking.status.in_(("pending", "confirmed")),
        )
        if exclude_booking_id is not None:
            stmt = stmt.where(Booking.id != exclude_booking_id)
        return db.scalar(stmt.limit(1)) is not None

    def get_active_booking_for_vehicle(self, db: Session, vehicle_id: int) -> Booking | None:
        return db.scalar(
            select(Booking)
            .where(
                Booking.vehicle_id == vehicle_id,
                Booking.status.in_(("confirmed", "pending")),
            )
            .order_by(Booking.reserved_start_at.asc(), Booking.id.asc())
            .limit(1)
        )

    def list_overdue_for_expiry(self, db: Session, now: datetime) -> list[Booking]:
        return list(
            db.scalars(
                select(Booking)
                .where(
                    Booking.status.in_(("pending", "confirmed")),
                    Booking.grace_expires_at < now,
                )
                .order_by(Booking.grace_expires_at.asc())
            )
        )


class SessionRepository:
    """Operational checks against parking_sessions for slot and vehicle availability."""

    def has_open_session_for_slot(self, db: Session, slot_id: int) -> bool:
        row = db.scalar(
            select(ParkingSession.id)
            .where(
                ParkingSession.slot_id == slot_id,
                ParkingSession.status.in_(("active", "paid_waiting_exit")),
            )
            .limit(1)
        )
        return row is not None

    def has_open_session_for_vehicle(self, db: Session, vehicle_id: int) -> bool:
        row = db.scalar(
            select(ParkingSession.id)
            .where(
                ParkingSession.vehicle_id == vehicle_id,
                ParkingSession.status.in_(("active", "paid_waiting_exit")),
            )
            .limit(1)
        )
        return row is not None

    def has_unpaid_session_for_vehicle(self, db: Session, vehicle_id: int) -> bool:
        row = db.scalar(
            select(ParkingSession.id)
            .where(
                ParkingSession.vehicle_id == vehicle_id,
                ParkingSession.status == "exited_unpaid",
            )
            .limit(1)
        )
        return row is not None

    def add(self, db: Session, session: ParkingSession) -> ParkingSession:
        db.add(session)
        db.flush()
        return session

    def get_by_id(self, db: Session, session_id: int) -> ParkingSession | None:
        return db.get(ParkingSession, session_id)

    def get_open_by_vehicle(self, db: Session, vehicle_id: int) -> ParkingSession | None:
        return db.scalar(
            select(ParkingSession)
            .where(
                ParkingSession.vehicle_id == vehicle_id,
                ParkingSession.status.in_(("active", "paid_waiting_exit")),
            )
            .limit(1)
        )

    def list_by_account(self, db: Session, account_id: int, *, limit: int = 100) -> list[ParkingSession]:
        return list(
            db.scalars(
                select(ParkingSession)
                .where(ParkingSession.account_id == account_id)
                .order_by(ParkingSession.check_in_at.desc(), ParkingSession.id.desc())
                .limit(limit)
            )
        )

    def list_for_operator(
        self,
        db: Session,
        *,
        status_filter: str = "open",
        limit: int = 100,
    ) -> list[ParkingSession]:
        stmt = select(ParkingSession)
        if status_filter == "open":
            stmt = stmt.where(ParkingSession.status.in_(("active", "paid_waiting_exit")))
        elif status_filter != "all":
            stmt = stmt.where(ParkingSession.status == status_filter)
        stmt = stmt.order_by(ParkingSession.check_in_at.desc(), ParkingSession.id.desc()).limit(limit)
        return list(db.scalars(stmt))

    def get_paid_sum(self, db: Session, session_id: int) -> int:
        val = db.scalar(
            select(func.coalesce(func.sum(Payment.amount_vnd), 0)).where(
                Payment.session_id == session_id,
                Payment.status == "paid",
            )
        )
        return int(val or 0)
