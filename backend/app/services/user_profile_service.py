"""User Profile service."""

from sqlalchemy.orm import Session

from app.core.database import begin_immediate
from app.core.exceptions import NotFoundError
from app.core.storage import normalize_relative_path
from app.models.accounts import UserProfile
from app.models.biometrics import FileDeletionQueue
from app.repositories.account_repo import AccountRepository
from app.repositories.system_repo import FileDeletionQueueRepository


class UserProfileService:
    """Manages reading and updating user_profiles without duplicating phone."""

    def __init__(
        self,
        account_repo: AccountRepository | None = None,
        deletion_repo: FileDeletionQueueRepository | None = None,
    ) -> None:
        self.account_repo = account_repo or AccountRepository()
        self.deletion_repo = deletion_repo or FileDeletionQueueRepository()

    def get_my_profile(self, db: Session, account_id: int) -> UserProfile:
        profile = self.account_repo.get_profile_by_account_id(db, account_id)
        if profile is None:
            raise NotFoundError("User profile not found.", code="PROFILE_NOT_FOUND")
        return profile

    def update_my_profile(
        self,
        db: Session,
        *,
        account_id: int,
        full_name: str | None = None,
        address: str | None = None,
        avatar_path: str | None = None,
    ) -> UserProfile:
        with begin_immediate(db):
            profile = self.account_repo.get_profile_by_account_id(db, account_id)
            if profile is None:
                raise NotFoundError("User profile not found.", code="PROFILE_NOT_FOUND")
            if full_name is not None:
                profile.full_name = full_name.strip()
            if address is not None:
                profile.address = address.strip() or None
            if avatar_path is not None:
                new_path = normalize_relative_path(avatar_path) if avatar_path.strip() else None
                old_path = profile.avatar_path
                if old_path and old_path != new_path:
                    self.deletion_repo.enqueue_if_not_pending(
                        db,
                        FileDeletionQueue(
                            entity_type="user_profile",
                            entity_id=profile.id,
                            file_path=old_path,
                            reason="avatar_replaced",
                        ),
                    )
                profile.avatar_path = new_path
            db.flush()
            db.refresh(profile)
            return profile
