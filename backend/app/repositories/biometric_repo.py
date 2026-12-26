"""Repositories for face_profiles and append-only face_consents."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.biometrics import FaceConsent, FaceProfile


class BiometricRepository:
    """Data access helpers for encrypted face profile metadata and consent ledger."""

    def get_profile_by_account_id(self, db: Session, account_id: int) -> FaceProfile | None:
        return db.scalar(select(FaceProfile).where(FaceProfile.account_id == account_id))

    def get_profile_by_id(self, db: Session, profile_id: int) -> FaceProfile | None:
        return db.get(FaceProfile, profile_id)

    def add_profile(self, db: Session, profile: FaceProfile) -> FaceProfile:
        db.add(profile)
        db.flush()
        return profile

    def add_consent(self, db: Session, consent: FaceConsent) -> FaceConsent:
        db.add(consent)
        db.flush()
        return consent

    def get_latest_consent(self, db: Session, account_id: int) -> FaceConsent | None:
        return db.scalar(
            select(FaceConsent)
            .where(FaceConsent.account_id == account_id)
            .order_by(FaceConsent.consented_at.desc(), FaceConsent.id.desc())
            .limit(1)
        )

    def list_consents(self, db: Session, account_id: int) -> list[FaceConsent]:
        return list(
            db.scalars(
                select(FaceConsent)
                .where(FaceConsent.account_id == account_id)
                .order_by(FaceConsent.consented_at.desc(), FaceConsent.id.desc())
            )
        )
