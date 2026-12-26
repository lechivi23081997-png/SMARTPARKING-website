"""Background worker to expire overdue bookings after the 15-minute grace window."""

from datetime import datetime

from sqlalchemy.orm import Session, sessionmaker

from app.services.booking_service import BookingService


class BookingExpiryWorker:
    """Periodically transitions un-checked-in bookings past grace_expires_at to 'expired'."""

    def __init__(self, booking_service: BookingService | None = None) -> None:
        self.booking_service = booking_service or BookingService()

    def run_once(
        self,
        session_factory: sessionmaker[Session],
        *,
        now: datetime | None = None,
    ) -> int:
        with session_factory() as db:
            return self.booking_service.expire_overdue_bookings(db, now=now)
