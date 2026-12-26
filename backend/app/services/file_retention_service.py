"""7-day gate/session image retention queuing and durable idempotent file deletion service."""

from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import begin_immediate
from app.core.storage import DEFAULT_STORAGE_ROOT, resolve_storage_path
from app.core.types import utc_now
from app.models.accounts import Account, Role
from app.models.biometrics import FaceProfile, FileDeletionQueue
from app.models.devices import GateEvent
from app.models.operations import ParkingSession
from app.repositories.system_repo import FileDeletionQueueRepository
from app.services.audit_log_service import AuditLogService
from app.services.notification_service import NotificationService


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _default_unlink(target: Path) -> None:
    target.unlink(missing_ok=True)


class FileRetentionService:
    """Enqueues 7-day-expired images and executes idempotent storage deletion without deleting DB history."""

    GATE_IMAGE_RETENTION_DAYS = 7

    def __init__(
        self,
        deletion_repo: FileDeletionQueueRepository | None = None,
        audit: AuditLogService | None = None,
        notifications: NotificationService | None = None,
    ) -> None:
        self.deletion_repo = deletion_repo or FileDeletionQueueRepository()
        self.audit = audit or AuditLogService()
        self.notifications = notifications or NotificationService()

    def _enqueue_unique(
        self,
        db: Session,
        *,
        entity_type: str,
        entity_id: int,
        file_path: str,
        reason: str,
        next_retry_at: datetime,
    ) -> bool:
        existing = db.scalar(
            select(FileDeletionQueue.id).where(
                FileDeletionQueue.file_path == file_path,
                FileDeletionQueue.status.in_(("pending", "processing")),
            )
        )
        if existing is not None:
            return False
        self.deletion_repo.enqueue_if_not_pending(
            db,
            FileDeletionQueue(
                entity_type=entity_type,
                entity_id=entity_id,
                file_path=file_path,
                reason=reason,
                next_retry_at=next_retry_at,
            ),
        )
        return True

    def enqueue_expired_gate_images(
        self,
        db: Session,
        *,
        now: datetime | None = None,
        retention_days: int = GATE_IMAGE_RETENTION_DAYS,
    ) -> int:
        """Enqueue expired gate_events and parking_sessions entry/exit images (> 7 days) without deleting rows."""
        now_dt = _as_utc(now).replace(microsecond=0) if now is not None else utc_now()
        cutoff = now_dt - timedelta(days=retention_days)
        enqueued = 0

        with begin_immediate(db):
            gate_events = list(
                db.scalars(
                    select(GateEvent).where(
                        GateEvent.occurred_at < cutoff,
                        GateEvent.snapshot_image_path.is_not(None),
                    )
                )
            )
            for ev in gate_events:
                if ev.snapshot_image_path and self._enqueue_unique(
                    db,
                    entity_type="gate_event",
                    entity_id=ev.id,
                    file_path=ev.snapshot_image_path,
                    reason="retention_7d_expired",
                    next_retry_at=now_dt,
                ):
                    enqueued += 1

            sessions = list(
                db.scalars(
                    select(ParkingSession).where(
                        ParkingSession.check_out_at.is_not(None),
                        ParkingSession.check_out_at < cutoff,
                    )
                )
            )
            for sess in sessions:
                if sess.entry_image_path and self._enqueue_unique(
                    db,
                    entity_type="parking_session",
                    entity_id=sess.id,
                    file_path=sess.entry_image_path,
                    reason="retention_7d_expired",
                    next_retry_at=now_dt,
                ):
                    enqueued += 1
                if sess.exit_image_path and self._enqueue_unique(
                    db,
                    entity_type="parking_session",
                    entity_id=sess.id,
                    file_path=sess.exit_image_path,
                    reason="retention_7d_expired",
                    next_retry_at=now_dt,
                ):
                    enqueued += 1

            db.flush()
            return enqueued

    def list_deletion_queue(
        self,
        db: Session,
        *,
        status: str | None = None,
        limit: int = 100,
    ) -> list[FileDeletionQueue]:
        return self.deletion_repo.list_items(db, status=status, limit=limit)

    def process_pending_deletions(
        self,
        session_factory: sessionmaker[Session],
        *,
        storage_root: Path = DEFAULT_STORAGE_ROOT,
        batch_size: int = 50,
        now: datetime | None = None,
        unlink_fn: Callable[[Path], None] | None = None,
    ) -> dict[str, int]:
        """Execute physical file deletions safely outside SQLite write locks, with retries and Admin alerts."""
        now_dt = _as_utc(now).replace(microsecond=0) if now is not None else utc_now()
        do_unlink = unlink_fn or _default_unlink

        work_items: list[tuple[int, str, int, str]] = []
        with session_factory() as db:
            with begin_immediate(db):
                due = self.deletion_repo.list_due_pending(db, now_dt, batch_size=batch_size)
                for item in due:
                    item.status = "processing"
                    work_items.append((item.id, item.entity_type, item.entity_id, item.file_path))
                db.flush()

        completed = 0
        retried = 0
        failed = 0

        for item_id, entity_type, entity_id, file_path in work_items:
            err_msg: str | None = None
            try:
                target = resolve_storage_path(file_path, storage_root=storage_root)
                do_unlink(target)
            except Exception as exc:  # noqa: BLE001
                err_msg = str(exc)

            with session_factory() as db:
                with begin_immediate(db):
                    item = self.deletion_repo.get_by_id(db, item_id)
                    if item is None:
                        continue
                    if err_msg is None:
                        item.status = "completed"
                        item.completed_at = now_dt
                        item.last_error = None
                        self._clear_deleted_metadata_in_tx(
                            db,
                            entity_type=entity_type,
                            entity_id=entity_id,
                            file_path=file_path,
                            completed_at=now_dt,
                        )
                        completed += 1
                    else:
                        item.retry_count += 1
                        item.last_error = err_msg
                        if item.retry_count >= item.max_retries:
                            item.status = "failed"
                            failed += 1
                            self.audit.record(
                                db,
                                actor_account_id=None,
                                actor_role="system",
                                action="FILE_DELETION_FAILED",
                                entity_type="file_deletion_queue",
                                entity_id=item.id,
                                after={
                                    "target_entity_type": entity_type,
                                    "target_entity_id": entity_id,
                                    "file_path": file_path,
                                    "retry_count": item.retry_count,
                                },
                                reason=err_msg,
                            )
                            admin_ids = list(
                                db.scalars(
                                    select(Account.id)
                                    .join(Role, Role.id == Account.role_id)
                                    .where(Role.code == "admin", Account.status == "active")
                                )
                            )
                            for admin_id in admin_ids:
                                self.notifications.notify(
                                    db,
                                    account_id=admin_id,
                                    category="system",
                                    title="Lỗi xóa file lưu trữ",
                                    message=f"Không thể xóa file {file_path} ({entity_type}) sau {item.retry_count} lần thử.",
                                    reference_type="file_deletion_queue",
                                    reference_id=item.id,
                                )
                        else:
                            backoff_seconds = 60 * (2 ** (item.retry_count - 1))
                            item.status = "pending"
                            item.next_retry_at = now_dt + timedelta(seconds=backoff_seconds)
                            retried += 1
                    db.flush()

        return {"completed": completed, "retried": retried, "failed": failed}

    def _clear_deleted_metadata_in_tx(
        self,
        db: Session,
        *,
        entity_type: str,
        entity_id: int,
        file_path: str,
        completed_at: datetime,
    ) -> None:
        """Clear file path fields on preserved DB records without ever deleting history rows."""
        if entity_type == "face_profile":
            profile = db.get(FaceProfile, entity_id)
            if profile is not None:
                profile.embedding_deleted_at = completed_at
                if profile.status == "revoked":
                    profile.status = "deleted"
        elif entity_type == "gate_event":
            ev = db.get(GateEvent, entity_id)
            if ev is not None and ev.snapshot_image_path == file_path:
                ev.snapshot_image_path = None
        elif entity_type == "parking_session":
            sess = db.get(ParkingSession, entity_id)
            if sess is not None:
                if sess.entry_image_path == file_path:
                    sess.entry_image_path = None
                if sess.exit_image_path == file_path:
                    sess.exit_image_path = None
