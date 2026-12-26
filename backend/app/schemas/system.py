"""Pydantic schemas for notifications and audit logs."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    account_id: int
    channel: str
    category: str
    title: str
    message: str
    reference_type: str | None
    reference_id: str | None
    is_read: int
    read_at: datetime | None
    created_at: datetime


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_account_id: int | None
    actor_role: str
    action: str
    entity_type: str
    entity_id: str
    before_json: str | None
    after_json: str | None
    reason: str | None
    ip_address: str | None
    created_at: datetime
