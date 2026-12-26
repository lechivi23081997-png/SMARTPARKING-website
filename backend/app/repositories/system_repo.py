"""Repositories for audit_logs, notifications, and file_deletion_queue."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.biometrics import FileDeletionQueue
from app.models.system import AuditLog, Notification


class AuditLogRepository:
    """Append-only access for audit_logs."""

    def add(self, db: Session, entry: AuditLog) -> AuditLog:
        db.add(entry)
        db.flush()
        return entry

    def list_logs(
        self,
        db: Session,
        *,
        entity_type: str | None = None,
        action: str | None = None,
        limit: int = 100,
    ) -> list[AuditLog]:
        stmt = select(AuditLog)
        if entity_type is not None:
            stmt = stmt.where(AuditLog.entity_type == entity_type)
        if action is not None:
            stmt = stmt.where(AuditLog.action == action)
        stmt = stmt.order_by(AuditLog.id.desc()).limit(limit)
        return list(db.scalars(stmt))


class NotificationRepository:
    """Data access helpers for in-app notifications."""

    def add(self, db: Session, notification: Notification) -> Notification:
        db.add(notification)
        db.flush()
        return notification

    def get_by_id(self, db: Session, notification_id: int) -> Notification | None:
        return db.get(Notification, notification_id)

    def list_for_account(self, db: Session, account_id: int, *, limit: int = 50) -> list[Notification]:
        return list(
            db.scalars(
                select(Notification)
                .where(Notification.account_id == account_id)
                .order_by(Notification.created_at.desc())
                .limit(limit)
            )
        )


class FileDeletionQueueRepository:
    """Helper to enqueue external files (e.g., replaced avatars) into file_deletion_queue."""

    def enqueue_if_not_pending(self, db: Session, item: FileDeletionQueue) -> FileDeletionQueue:
        existing = db.scalar(
            select(FileDeletionQueue).where(
                FileDeletionQueue.file_path == item.file_path,
                FileDeletionQueue.status.in_(("pending", "processing")),
            )
        )
        if existing is not None:
            return existing
        db.add(item)
        db.flush()
        return item

    def get_by_id(self, db: Session, item_id: int) -> FileDeletionQueue | None:
        return db.get(FileDeletionQueue, item_id)

    def list_items(
        self,
        db: Session,
        *,
        status: str | None = None,
        limit: int = 100,
    ) -> list[FileDeletionQueue]:
        stmt = select(FileDeletionQueue)
        if status is not None:
            stmt = stmt.where(FileDeletionQueue.status == status)
        stmt = stmt.order_by(FileDeletionQueue.id.desc()).limit(limit)
        return list(db.scalars(stmt))

    def list_due_pending(
        self,
        db: Session,
        now: datetime,
        *,
        batch_size: int = 50,
    ) -> list[FileDeletionQueue]:
        return list(
            db.scalars(
                select(FileDeletionQueue)
                .where(
                    FileDeletionQueue.status == "pending",
                    FileDeletionQueue.next_retry_at <= now,
                )
                .order_by(FileDeletionQueue.next_retry_at.asc(), FileDeletionQueue.id.asc())
                .limit(batch_size)
            )
        )
