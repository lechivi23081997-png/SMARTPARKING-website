"""Background worker for 7-day gate/session image retention and file_deletion_queue processing."""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from app.core.storage import DEFAULT_STORAGE_ROOT
from app.services.file_retention_service import FileRetentionService


class FileDeletionWorker:
    """Enqueues 7-day expired images and processes pending physical file deletions."""

    def __init__(self, retention_service: FileRetentionService | None = None) -> None:
        self.retention_service = retention_service or FileRetentionService()

    def run_once(
        self,
        session_factory: sessionmaker[Session],
        *,
        storage_root: Path = DEFAULT_STORAGE_ROOT,
        now: datetime | None = None,
        batch_size: int = 50,
        unlink_fn: Callable[[Path], None] | None = None,
    ) -> dict[str, int]:
        with session_factory() as db:
            enqueued = self.retention_service.enqueue_expired_gate_images(db, now=now)

        summary = self.retention_service.process_pending_deletions(
            session_factory,
            storage_root=storage_root,
            batch_size=batch_size,
            now=now,
            unlink_fn=unlink_fn,
        )
        summary["enqueued"] = enqueued
        return summary
