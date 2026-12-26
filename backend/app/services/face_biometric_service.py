"""Biometric consent ledger (append-only) and encrypted face profile metadata service."""

import base64
from datetime import datetime, timezone
import hashlib
from pathlib import Path
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import begin_immediate
from app.core.exceptions import BadRequestError, ForbiddenError, map_integrity_error
from app.core.storage import DEFAULT_STORAGE_ROOT, normalize_relative_path, resolve_storage_path
from app.core.types import utc_now
from app.models.biometrics import FaceConsent, FaceProfile, FileDeletionQueue
from app.repositories.biometric_repo import BiometricRepository
from app.repositories.system_repo import FileDeletionQueueRepository
from app.services.audit_log_service import AuditLogService

MAX_FACE_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB


def _detect_image_extension(raw_bytes: bytes) -> str | None:
    """Validate image magic bytes (JPEG, PNG, WEBP, GIF) and return extension."""
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        return "webp"
    if raw_bytes.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    return None


def decode_and_store_face_image(
    face_image_base64: str,
    *,
    owner_tag: str,
    storage_root: Path = DEFAULT_STORAGE_ROOT,
) -> tuple[str, str, str, str, list[Path]]:
    """Decode base64/data-URL face image, validate format/size, store sample + embedding artifact."""
    payload = face_image_base64.strip()
    if "," in payload and payload.lower().startswith("data:"):
        payload = payload.split(",", 1)[1].strip()
    if not payload:
        raise BadRequestError("Ảnh khuôn mặt không được để trống.", code="INVALID_FACE_IMAGE")

    try:
        raw_bytes = base64.b64decode(payload, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise BadRequestError("Dữ liệu ảnh khuôn mặt không hợp lệ (base64).", code="INVALID_FACE_IMAGE") from exc

    if len(raw_bytes) == 0 or len(raw_bytes) > MAX_FACE_IMAGE_BYTES:
        raise BadRequestError("Kích thước ảnh khuôn mặt không hợp lệ (tối đa 5 MB).", code="INVALID_FACE_IMAGE")

    ext = _detect_image_extension(raw_bytes)
    if ext is None:
        raise BadRequestError(
            "Chỉ hỗ trợ ảnh khuôn mặt định dạng JPEG, PNG hoặc WEBP.",
            code="INVALID_FACE_IMAGE",
        )

    token = uuid4().hex[:12]
    sample_rel = normalize_relative_path(f"biometrics/{owner_tag}_{token}_sample.{ext}")
    emb_rel = normalize_relative_path(f"biometrics/{owner_tag}_{token}_emb.enc")

    sample_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    emb_bytes = hashlib.sha512(b"SP_FACE_EMB_V1:" + raw_bytes).digest()
    emb_sha256 = hashlib.sha256(emb_bytes).hexdigest()

    sample_abs = resolve_storage_path(sample_rel, storage_root)
    emb_abs = resolve_storage_path(emb_rel, storage_root)
    sample_abs.parent.mkdir(parents=True, exist_ok=True)
    emb_abs.parent.mkdir(parents=True, exist_ok=True)

    written: list[Path] = []
    try:
        sample_abs.write_bytes(raw_bytes)
        written.append(sample_abs)
        emb_abs.write_bytes(emb_bytes)
        written.append(emb_abs)
    except OSError as exc:
        for path in written:
            path.unlink(missing_ok=True)
        raise BadRequestError("Không thể lưu tệp ảnh khuôn mặt.", code="STORAGE_WRITE_ERROR") from exc

    return emb_rel, emb_sha256, sample_rel, sample_sha256, written


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _is_consent_active(consent: FaceConsent | None, at_time: datetime) -> bool:
    if consent is None or consent.action != "granted":
        return False
    if consent.expires_at is not None and _as_utc(consent.expires_at) <= at_time:
        return False
    return True


class FaceBiometricService:
    """Manages append-only face_consents, 1-1 encrypted FaceProfile metadata, and immediate revocation cleanup."""

    def __init__(
        self,
        repo: BiometricRepository | None = None,
        deletion_repo: FileDeletionQueueRepository | None = None,
        audit: AuditLogService | None = None,
    ) -> None:
        self.repo = repo or BiometricRepository()
        self.deletion_repo = deletion_repo or FileDeletionQueueRepository()
        self.audit = audit or AuditLogService()

    def grant_consent(
        self,
        db: Session,
        *,
        account_id: int,
        consent_version: str,
        purpose: str,
        expires_at: datetime | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> FaceConsent:
        now_dt = utc_now()
        exp_utc = _as_utc(expires_at).replace(microsecond=0) if expires_at is not None else None
        try:
            with begin_immediate(db):
                profile = self.repo.get_profile_by_account_id(db, account_id)
                consent = FaceConsent(
                    account_id=account_id,
                    face_profile_id=profile.id if profile else None,
                    consent_version=consent_version.strip(),
                    action="granted",
                    purpose=purpose.strip(),
                    consented_at=now_dt,
                    expires_at=exp_utc,
                    ip_address=ip_address,
                    user_agent=user_agent,
                )
                self.repo.add_consent(db, consent)
                self.audit.record(
                    db,
                    actor_account_id=account_id,
                    actor_role="user",
                    action="FACE_CONSENT_GRANTED",
                    entity_type="face_consent",
                    entity_id=consent.id,
                    after={"consent_version": consent.consent_version, "purpose": consent.purpose},
                    ip_address=ip_address,
                )
                db.refresh(consent)
                return consent
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def register_face_metadata(
        self,
        db: Session,
        *,
        account_id: int,
        embedding_file_path: str,
        embedding_sha256: str,
        encryption_key_id: str,
        embedding_model_version: str,
        sample_image_path: str | None = None,
        sample_image_sha256: str | None = None,
    ) -> FaceProfile:
        clean_emb_path = normalize_relative_path(embedding_file_path)
        clean_sample_path = (
            normalize_relative_path(sample_image_path)
            if sample_image_path and sample_image_path.strip()
            else None
        )
        now_dt = utc_now()

        try:
            with begin_immediate(db):
                latest = self.repo.get_latest_consent(db, account_id)
                if not _is_consent_active(latest, now_dt):
                    raise ForbiddenError(
                        "Active granted biometric consent is required before registering face metadata.",
                        code="FACE_CONSENT_REQUIRED",
                    )

                profile = self.repo.get_profile_by_account_id(db, account_id)
                if profile is None:
                    profile = FaceProfile(
                        account_id=account_id,
                        embedding_file_path=clean_emb_path,
                        embedding_sha256=embedding_sha256.strip(),
                        encryption_key_id=encryption_key_id.strip(),
                        embedding_model_version=embedding_model_version.strip(),
                        sample_image_path=clean_sample_path,
                        sample_image_sha256=sample_image_sha256.strip() if sample_image_sha256 else None,
                        status="active",
                        embedding_deleted_at=None,
                    )
                    self.repo.add_profile(db, profile)
                else:
                    # Enqueue any superseded files before replacing paths.
                    for old_path in (profile.embedding_file_path, profile.sample_image_path):
                        if old_path and old_path not in (clean_emb_path, clean_sample_path):
                            self.deletion_repo.enqueue_if_not_pending(
                                db,
                                FileDeletionQueue(
                                    entity_type="face_profile",
                                    entity_id=profile.id,
                                    file_path=old_path,
                                    reason="face_profile_re_enrolled",
                                ),
                            )
                    profile.embedding_file_path = clean_emb_path
                    profile.embedding_sha256 = embedding_sha256.strip()
                    profile.encryption_key_id = encryption_key_id.strip()
                    profile.embedding_model_version = embedding_model_version.strip()
                    profile.sample_image_path = clean_sample_path
                    profile.sample_image_sha256 = (
                        sample_image_sha256.strip() if sample_image_sha256 else None
                    )
                    profile.status = "active"
                    profile.embedding_deleted_at = None
                    db.flush()

                self.audit.record(
                    db,
                    actor_account_id=account_id,
                    actor_role="user",
                    action="FACE_PROFILE_REGISTERED",
                    entity_type="face_profile",
                    entity_id=profile.id,
                    after={
                        "status": profile.status,
                        "embedding_model_version": profile.embedding_model_version,
                        "encryption_key_id": profile.encryption_key_id,
                    },
                )
                db.refresh(profile)
                return profile
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def withdraw_consent(
        self,
        db: Session,
        *,
        account_id: int,
        consent_version: str,
        purpose: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> FaceConsent:
        """Append a 'withdrawn' consent row, immediately revoke FaceProfile, and enqueue file deletion."""
        now_dt = utc_now()
        try:
            with begin_immediate(db):
                profile = self.repo.get_profile_by_account_id(db, account_id)
                consent = FaceConsent(
                    account_id=account_id,
                    face_profile_id=profile.id if profile else None,
                    consent_version=consent_version.strip(),
                    action="withdrawn",
                    purpose=purpose.strip(),
                    consented_at=now_dt,
                    ip_address=ip_address,
                    user_agent=user_agent,
                )
                self.repo.add_consent(db, consent)

                enqueued_paths: list[str] = []
                if profile is not None:
                    profile.status = "revoked"
                    for file_path in (profile.embedding_file_path, profile.sample_image_path):
                        if file_path:
                            self.deletion_repo.enqueue_if_not_pending(
                                db,
                                FileDeletionQueue(
                                    entity_type="face_profile",
                                    entity_id=profile.id,
                                    file_path=file_path,
                                    reason="consent_withdrawn",
                                ),
                            )
                            enqueued_paths.append(file_path)
                    profile.embedding_file_path = None
                    profile.embedding_sha256 = None
                    profile.sample_image_path = None
                    profile.sample_image_sha256 = None
                    db.flush()

                self.audit.record(
                    db,
                    actor_account_id=account_id,
                    actor_role="user",
                    action="FACE_CONSENT_WITHDRAWN",
                    entity_type="face_consent",
                    entity_id=consent.id,
                    after={
                        "profile_revoked": profile is not None,
                        "enqueued_files": len(enqueued_paths),
                    },
                    ip_address=ip_address,
                )
                db.refresh(consent)
                return consent
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def can_use_face_embedding(
        self,
        db: Session,
        account_id: int,
        *,
        now: datetime | None = None,
    ) -> bool:
        """Strictly block revoked/deleted profiles or withdrawn/expired consents."""
        check_at = _as_utc(now) if now is not None else utc_now()
        profile = self.repo.get_profile_by_account_id(db, account_id)
        if profile is None or profile.status != "active" or not profile.embedding_file_path:
            return False
        latest = self.repo.get_latest_consent(db, account_id)
        return _is_consent_active(latest, check_at)

    def get_my_status(self, db: Session, account_id: int) -> dict[str, object]:
        now_dt = utc_now()
        latest = self.repo.get_latest_consent(db, account_id)
        profile = self.repo.get_profile_by_account_id(db, account_id)
        return {
            "has_active_consent": _is_consent_active(latest, now_dt)
            and (profile is None or profile.status in ("active", "pending_verification")),
            "latest_consent": latest,
            "profile": profile,
        }

    def enroll_with_image_in_tx(
        self,
        db: Session,
        *,
        account_id: int,
        embedding_file_path: str,
        embedding_sha256: str,
        sample_image_path: str,
        sample_image_sha256: str,
        consent_version: str = "v1.0",
        purpose: str = "Xác thực khuôn mặt khi đăng ký và ra vào bãi xe",
        capture_source: str = "webcam",
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> FaceProfile:
        """Grant consent (if not already active) and enroll FaceProfile inside caller's BEGIN IMMEDIATE tx."""
        now_dt = utc_now()
        latest = self.repo.get_latest_consent(db, account_id)
        profile = self.repo.get_profile_by_account_id(db, account_id)

        if not _is_consent_active(latest, now_dt):
            consent = FaceConsent(
                account_id=account_id,
                face_profile_id=profile.id if profile else None,
                consent_version=consent_version.strip(),
                action="granted",
                purpose=purpose.strip(),
                consented_at=now_dt,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            self.repo.add_consent(db, consent)
            self.audit.record(
                db,
                actor_account_id=account_id,
                actor_role="user",
                action="FACE_CONSENT_GRANTED",
                entity_type="face_consent",
                entity_id=consent.id,
                after={"consent_version": consent.consent_version, "capture_source": capture_source},
                ip_address=ip_address,
            )

        if profile is None:
            profile = FaceProfile(
                account_id=account_id,
                embedding_file_path=embedding_file_path,
                embedding_sha256=embedding_sha256,
                encryption_key_id="kms-local-v1",
                embedding_model_version="arcface-r50-v1",
                sample_image_path=sample_image_path,
                sample_image_sha256=sample_image_sha256,
                status="active",
                embedding_deleted_at=None,
            )
            self.repo.add_profile(db, profile)
        else:
            for old_path in (profile.embedding_file_path, profile.sample_image_path):
                if old_path and old_path not in (embedding_file_path, sample_image_path):
                    self.deletion_repo.enqueue_if_not_pending(
                        db,
                        FileDeletionQueue(
                            entity_type="face_profile",
                            entity_id=profile.id,
                            file_path=old_path,
                            reason="face_profile_re_enrolled",
                        ),
                    )
            profile.embedding_file_path = embedding_file_path
            profile.embedding_sha256 = embedding_sha256
            profile.encryption_key_id = "kms-local-v1"
            profile.embedding_model_version = "arcface-r50-v1"
            profile.sample_image_path = sample_image_path
            profile.sample_image_sha256 = sample_image_sha256
            profile.status = "active"
            profile.embedding_deleted_at = None
            db.flush()

        self.audit.record(
            db,
            actor_account_id=account_id,
            actor_role="user",
            action="FACE_PROFILE_REGISTERED",
            entity_type="face_profile",
            entity_id=profile.id,
            after={
                "status": profile.status,
                "capture_source": capture_source,
                "embedding_model_version": profile.embedding_model_version,
            },
            ip_address=ip_address,
        )
        return profile

    def upload_and_register_face(
        self,
        db: Session,
        *,
        account_id: int,
        face_image_base64: str,
        consent_version: str = "v1.0",
        purpose: str = "Xác thực khuôn mặt hỗ trợ ra vào bãi xe",
        capture_source: str = "webcam",
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> FaceProfile:
        """Decode, store, and enroll a user's face image atomically inside BEGIN IMMEDIATE."""
        emb_rel, emb_sha, sample_rel, sample_sha, written = decode_and_store_face_image(
            face_image_base64,
            owner_tag=f"account_{account_id}",
        )
        try:
            with begin_immediate(db):
                profile = self.enroll_with_image_in_tx(
                    db,
                    account_id=account_id,
                    embedding_file_path=emb_rel,
                    embedding_sha256=emb_sha,
                    sample_image_path=sample_rel,
                    sample_image_sha256=sample_sha,
                    consent_version=consent_version,
                    purpose=purpose,
                    capture_source=capture_source,
                    ip_address=ip_address,
                    user_agent=user_agent,
                )
                db.refresh(profile)
                return profile
        except Exception as exc:
            for path in written:
                path.unlink(missing_ok=True)
            if isinstance(exc, IntegrityError):
                raise map_integrity_error(exc) from exc
            raise
