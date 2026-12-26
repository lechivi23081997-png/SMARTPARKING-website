"""Biometric consent (append-only) and encrypted face profile endpoints (/api/v1/biometrics)."""

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.api.v1.deps import TokenContext, require_roles
from app.core.database import get_db
from app.schemas.biometric import (
    ConsentGrantRequest,
    ConsentWithdrawRequest,
    FaceConsentResponse,
    FaceImageUploadRequest,
    FaceProfileResponse,
    FaceRegisterMetadataRequest,
    FaceStatusResponse,
)
from app.services.face_biometric_service import FaceBiometricService

router = APIRouter(prefix="/biometrics", tags=["biometrics"])


@router.post("/consent/grant", status_code=status.HTTP_201_CREATED, response_model=FaceConsentResponse)
def grant_face_consent(
    body: ConsentGrantRequest,
    request: Request,
    ctx: TokenContext = Depends(require_roles("user")),
    db: Session = Depends(get_db),
) -> FaceConsentResponse:
    consent = FaceBiometricService().grant_consent(
        db,
        account_id=ctx.account.id,
        consent_version=body.consent_version,
        purpose=body.purpose,
        expires_at=body.expires_at,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    return FaceConsentResponse.model_validate(consent)


@router.post("/consent/withdraw", status_code=status.HTTP_201_CREATED, response_model=FaceConsentResponse)
def withdraw_face_consent(
    body: ConsentWithdrawRequest,
    request: Request,
    ctx: TokenContext = Depends(require_roles("user")),
    db: Session = Depends(get_db),
) -> FaceConsentResponse:
    consent = FaceBiometricService().withdraw_consent(
        db,
        account_id=ctx.account.id,
        consent_version=body.consent_version,
        purpose=body.purpose,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    return FaceConsentResponse.model_validate(consent)


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=FaceProfileResponse)
def register_face_metadata(
    body: FaceRegisterMetadataRequest,
    ctx: TokenContext = Depends(require_roles("user")),
    db: Session = Depends(get_db),
) -> FaceProfileResponse:
    profile = FaceBiometricService().register_face_metadata(
        db,
        account_id=ctx.account.id,
        embedding_file_path=body.embedding_file_path,
        embedding_sha256=body.embedding_sha256,
        encryption_key_id=body.encryption_key_id,
        embedding_model_version=body.embedding_model_version,
        sample_image_path=body.sample_image_path,
        sample_image_sha256=body.sample_image_sha256,
    )
    return FaceProfileResponse.model_validate(profile)


@router.post("/upload-face", status_code=status.HTTP_201_CREATED, response_model=FaceProfileResponse)
def upload_face_image(
    body: FaceImageUploadRequest,
    request: Request,
    ctx: TokenContext = Depends(require_roles("user")),
    db: Session = Depends(get_db),
) -> FaceProfileResponse:
    profile = FaceBiometricService().upload_and_register_face(
        db,
        account_id=ctx.account.id,
        face_image_base64=body.face_image_base64,
        consent_version=body.consent_version,
        purpose=body.purpose,
        capture_source=body.capture_source,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    return FaceProfileResponse.model_validate(profile)


@router.get("/me", response_model=FaceStatusResponse)
def get_my_biometric_status(
    ctx: TokenContext = Depends(require_roles("user")),
    db: Session = Depends(get_db),
) -> FaceStatusResponse:
    info = FaceBiometricService().get_my_status(db, ctx.account.id)
    latest = info["latest_consent"]
    profile = info["profile"]
    return FaceStatusResponse(
        has_active_consent=bool(info["has_active_consent"]),
        latest_consent=FaceConsentResponse.model_validate(latest) if latest is not None else None,
        profile=FaceProfileResponse.model_validate(profile) if profile is not None else None,
    )
