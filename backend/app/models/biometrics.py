"""SQLAlchemy models for face_profiles, face_consents, and file_deletion_queue."""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.types import UTCDateTime, utc_now


class FaceProfile(Base):
    """Metadata for encrypted Face Embedding stored outside SQLite (1-1 with accounts)."""

    __tablename__ = "face_profiles"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_verification','active','revoked','deleted')",
            name="ck_face_profiles_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    embedding_file_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    embedding_sha256: Mapped[str | None] = mapped_column(Text, nullable=True)
    encryption_key_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    embedding_model_version: Mapped[str] = mapped_column(Text, nullable=False)
    sample_image_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    sample_image_sha256: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending_verification")
    embedding_deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )


class FaceConsent(Base):
    """Append-only ledger of biometric consent grants and withdrawals."""

    __tablename__ = "face_consents"
    __table_args__ = (
        CheckConstraint("action IN ('granted','withdrawn')", name="ck_face_consents_action"),
        Index("idx_face_consents_account_time", "account_id", text("consented_at DESC")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    face_profile_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("face_profiles.id", ondelete="RESTRICT"),
        nullable=True,
    )
    consent_version: Mapped[str] = mapped_column(Text, nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    consented_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)


class FileDeletionQueue(Base):
    """Durable retry queue for deleting external files (embeddings, gate/session images)."""

    __tablename__ = "file_deletion_queue"
    __table_args__ = (
        CheckConstraint(
            "entity_type IN ('face_profile','gate_event','parking_session','plate_change_request','user_profile')",
            name="ck_deletion_queue_entity_type",
        ),
        CheckConstraint(
            "status IN ('pending','processing','completed','failed')",
            name="ck_deletion_queue_status",
        ),
        CheckConstraint("retry_count >= 0", name="ck_deletion_queue_retry_count"),
        CheckConstraint("max_retries > 0", name="ck_deletion_queue_max_retries"),
        Index("idx_deletion_queue_poll", "status", "next_retry_at"),
        Index(
            "uq_deletion_queue_pending_path",
            "file_path",
            unique=True,
            sqlite_where=text("status IN ('pending','processing')"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_type: Mapped[str] = mapped_column(Text, nullable=False)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    next_retry_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )
