"""Pydantic schemas for biometric consent, face profiles, and file_deletion_queue."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class FaceImageUploadRequest(BaseModel):
    face_image_base64: str = Field(..., min_length=32)
    consent_version: str = Field(default="v1.0", min_length=1, max_length=40)
    purpose: str = Field(default="Xác thực khuôn mặt hỗ trợ ra vào bãi xe", min_length=3, max_length=300)
    capture_source: Literal["webcam", "upload"] = "webcam"


class ConsentGrantRequest(BaseModel):
    consent_version: str = Field(..., min_length=1, max_length=40)
    purpose: str = Field(..., min_length=3, max_length=300)
    expires_at: datetime | None = None


class ConsentWithdrawRequest(BaseModel):
    consent_version: str = Field(..., min_length=1, max_length=40)
    purpose: str = Field(default="withdraw_face_recognition", min_length=3, max_length=300)


class FaceRegisterMetadataRequest(BaseModel):
    embedding_file_path: str = Field(..., min_length=1, max_length=255)
    embedding_sha256: str = Field(..., min_length=16, max_length=128)
    encryption_key_id: str = Field(..., min_length=1, max_length=80)
    embedding_model_version: str = Field(..., min_length=1, max_length=80)
    sample_image_path: str | None = Field(default=None, max_length=255)
    sample_image_sha256: str | None = Field(default=None, max_length=128)


class FaceConsentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    account_id: int
    face_profile_id: int | None
    consent_version: str
    action: str
    purpose: str
    consented_at: datetime
    expires_at: datetime | None
    created_at: datetime


class FaceProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    account_id: int
    embedding_file_path: str | None
    embedding_sha256: str | None
    encryption_key_id: str | None
    embedding_model_version: str
    sample_image_path: str | None
    status: str
    embedding_deleted_at: datetime | None
    created_at: datetime
    updated_at: datetime


class FaceStatusResponse(BaseModel):
    has_active_consent: bool
    latest_consent: FaceConsentResponse | None
    profile: FaceProfileResponse | None


class FileDeletionQueueResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    entity_type: str
    entity_id: int
    file_path: str
    reason: str
    status: str
    retry_count: int
    max_retries: int
    next_retry_at: datetime
    last_error: str | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
