"""Append-only Audit Log service."""

import json
from typing import Any

from sqlalchemy.orm import Session

from app.models.system import AuditLog
from app.repositories.system_repo import AuditLogRepository


class AuditLogService:
    """Records immutable audit entries inside the caller's active transaction."""

    def __init__(self, repo: AuditLogRepository | None = None) -> None:
        self.repo = repo or AuditLogRepository()

    def record(
        self,
        db: Session,
        *,
        actor_account_id: int | None,
        actor_role: str,
        action: str,
        entity_type: str,
        entity_id: str | int,
        before: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None,
        reason: str | None = None,
        ip_address: str | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            actor_account_id=actor_account_id,
            actor_role=actor_role,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            before_json=json.dumps(before, ensure_ascii=False) if before is not None else None,
            after_json=json.dumps(after, ensure_ascii=False) if after is not None else None,
            reason=reason,
            ip_address=ip_address,
        )
        return self.repo.add(db, entry)

    def list_logs(
        self,
        db: Session,
        *,
        entity_type: str | None = None,
        action: str | None = None,
        limit: int = 100,
    ) -> list[AuditLog]:
        return self.repo.list_logs(db, entity_type=entity_type, action=action, limit=limit)
