"""In-app Notification service."""

from sqlalchemy.orm import Session

from app.core.database import begin_immediate
from app.core.exceptions import ForbiddenError, NotFoundError
from app.core.types import utc_now
from app.models.system import Notification
from app.repositories.system_repo import NotificationRepository


class NotificationService:
    """Manages in-app notifications (channel='in_app' only)."""

    def __init__(self, repo: NotificationRepository | None = None) -> None:
        self.repo = repo or NotificationRepository()

    def notify(
        self,
        db: Session,
        *,
        account_id: int,
        category: str,
        title: str,
        message: str,
        reference_type: str | None = None,
        reference_id: str | int | None = None,
    ) -> Notification:
        """Create an in-app notification inside the caller's active transaction."""
        record = Notification(
            account_id=account_id,
            channel="in_app",
            category=category,
            title=title,
            message=message,
            reference_type=reference_type,
            reference_id=str(reference_id) if reference_id is not None else None,
            is_read=0,
        )
        return self.repo.add(db, record)

    def list_for_account(self, db: Session, account_id: int, *, limit: int = 50) -> list[Notification]:
        return self.repo.list_for_account(db, account_id, limit=limit)

    def mark_read(self, db: Session, *, notification_id: int, account_id: int) -> Notification:
        with begin_immediate(db):
            record = self.repo.get_by_id(db, notification_id)
            if record is None:
                raise NotFoundError("Notification not found.", code="NOTIFICATION_NOT_FOUND")
            if record.account_id != account_id:
                raise ForbiddenError("Cannot modify another user's notification.")
            if record.is_read == 0:
                record.is_read = 1
                record.read_at = utc_now()
            db.flush()
            db.refresh(record)
            return record
