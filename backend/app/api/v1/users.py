"""User profile, password change, and in-app notification endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.deps import TokenContext, get_current_token_context
from app.core.database import get_db
from app.schemas.auth import MessageResponse, PasswordChangeRequest
from app.schemas.profile import ProfileResponse, ProfileUpdateRequest
from app.schemas.system import NotificationResponse
from app.services.auth_service import AuthService
from app.services.notification_service import NotificationService
from app.services.user_profile_service import UserProfileService

router = APIRouter(tags=["users"])


@router.get("/users/me", response_model=ProfileResponse)
def get_my_profile(
    ctx: TokenContext = Depends(get_current_token_context),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    profile = UserProfileService().get_my_profile(db, ctx.account.id)
    return ProfileResponse.model_validate(profile)


@router.patch("/users/me", response_model=ProfileResponse)
def update_my_profile(
    body: ProfileUpdateRequest,
    ctx: TokenContext = Depends(get_current_token_context),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    profile = UserProfileService().update_my_profile(
        db,
        account_id=ctx.account.id,
        full_name=body.full_name,
        address=body.address,
        avatar_path=body.avatar_path,
    )
    return ProfileResponse.model_validate(profile)


@router.post("/users/me/password", response_model=MessageResponse)
def change_my_password(
    body: PasswordChangeRequest,
    ctx: TokenContext = Depends(get_current_token_context),
    db: Session = Depends(get_db),
) -> MessageResponse:
    AuthService().change_password(
        db,
        account_id=ctx.account.id,
        actor_role=ctx.role,
        current_password=body.current_password,
        new_password=body.new_password,
        current_jti=ctx.jti,
        current_exp=ctx.exp,
    )
    return MessageResponse(message="Password changed successfully. Please log in again.")


@router.get("/notifications", response_model=list[NotificationResponse])
def list_notifications(
    limit: int = Query(default=50, ge=1, le=200),
    ctx: TokenContext = Depends(get_current_token_context),
    db: Session = Depends(get_db),
) -> list[NotificationResponse]:
    items = NotificationService().list_for_account(db, ctx.account.id, limit=limit)
    return [NotificationResponse.model_validate(item) for item in items]


@router.patch("/notifications/{notification_id}/read", response_model=NotificationResponse)
def mark_notification_read(
    notification_id: int,
    ctx: TokenContext = Depends(get_current_token_context),
    db: Session = Depends(get_db),
) -> NotificationResponse:
    item = NotificationService().mark_read(
        db,
        notification_id=notification_id,
        account_id=ctx.account.id,
    )
    return NotificationResponse.model_validate(item)
