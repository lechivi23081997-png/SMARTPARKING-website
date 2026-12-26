"""Authentication, Argon2id, 24h JWT, durable revocation, and Admin account governance."""

from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import begin_immediate
from app.core.exceptions import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
    map_integrity_error,
)
from app.core.security import create_access_token, hash_password, verify_password
from app.core.types import utc_now
from app.models.accounts import Account, UserProfile
from app.models.biometrics import FaceProfile
from app.models.vehicles import Vehicle
from app.repositories.account_repo import AccountRepository
from app.repositories.vehicle_repo import VehicleRepository
from app.services.audit_log_service import AuditLogService
from app.services.face_biometric_service import FaceBiometricService, decode_and_store_face_image
from app.services.vehicle_service import normalize_plate


def normalize_phone(phone: str) -> str:
    """Normalize phone number by removing spaces and dashes."""
    return phone.strip().replace(" ", "").replace("-", "")


def _next_revocation_timestamp(now: datetime, current_revoked_before: datetime | None) -> datetime:
    """Advance token_revoked_before monotonically so same-second revocations always beat prior tokens."""
    if current_revoked_before is None:
        return now
    if int(now.timestamp()) <= int(current_revoked_before.timestamp()):
        return current_revoked_before + timedelta(seconds=1)
    return now


class AuthService:
    """Handles registration, phone+password login, durable JWT revocation, and Admin user actions."""

    def __init__(
        self,
        repo: AccountRepository | None = None,
        audit_service: AuditLogService | None = None,
    ) -> None:
        self.repo = repo or AccountRepository()
        self.audit = audit_service or AuditLogService()

    def _create_account_with_profile(
        self,
        db: Session,
        *,
        role_code: str,
        phone: str,
        password: str,
        full_name: str,
        email: str | None,
        actor_account_id: int | None,
        actor_role: str,
        audit_action: str,
    ) -> tuple[Account, str]:
        role = self.repo.get_role_by_code(db, role_code)
        if role is None:
            raise NotFoundError(f"Role {role_code!r} not seeded.", code="ROLE_NOT_FOUND")

        clean_phone = normalize_phone(phone)
        clean_email = email.strip().lower() if email and email.strip() else None

        account = Account(
            role_id=role.id,
            phone=clean_phone,
            email=clean_email,
            password_hash=hash_password(password),
            status="active",
        )
        self.repo.add_account(db, account)

        profile = UserProfile(
            account_id=account.id,
            full_name=full_name.strip(),
        )
        self.repo.add_profile(db, profile)

        self.audit.record(
            db,
            actor_account_id=actor_account_id or account.id,
            actor_role=actor_role,
            action=audit_action,
            entity_type="account",
            entity_id=account.id,
            after={"phone": clean_phone, "role": role_code, "status": "active"},
        )
        return account, role.code

    def _assert_public_user_role(self, requested_role: str | None) -> None:
        """Strictly forbid public self-registration of admin/operator or any non-user role."""
        if requested_role is not None and requested_role.strip().lower() != "user":
            raise ForbiddenError(
                "Đăng ký công khai chỉ cho phép tài khoản Khách hàng (user). Không được phép tự đăng ký Admin hoặc Operator.",
                code="ROLE_REGISTRATION_FORBIDDEN",
            )

    def register_user(
        self,
        db: Session,
        *,
        phone: str,
        password: str,
        full_name: str,
        email: str | None = None,
        requested_role: str | None = None,
    ) -> tuple[Account, str, str]:
        self._assert_public_user_role(requested_role)
        try:
            with begin_immediate(db):
                account, role_code = self._create_account_with_profile(
                    db,
                    role_code="user",
                    phone=phone,
                    password=password,
                    full_name=full_name,
                    email=email,
                    actor_account_id=None,
                    actor_role="user",
                    audit_action="USER_REGISTERED",
                )
                token, _jti, _exp = create_access_token(account.id, role_code)
                db.refresh(account)
                return account, role_code, token
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def register_user_complete(
        self,
        db: Session,
        *,
        phone: str,
        password: str,
        full_name: str,
        email: str | None = None,
        requested_role: str | None = None,
        plate_number: str,
        vehicle_type: str,
        brand: str | None = None,
        model: str | None = None,
        color: str | None = None,
        face_consent_accepted: bool = True,
        face_image_base64: str,
        capture_source: str = "webcam",
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> tuple[Account, str, str, Vehicle, FaceProfile]:
        """Atomically register a User completing all 3 steps: Account + 1 Vehicle + Face Verification."""
        self._assert_public_user_role(requested_role)
        if not face_consent_accepted:
            raise BadRequestError(
                "Bạn cần đồng ý xác thực khuôn mặt để hoàn tất kích hoạt tài khoản.",
                code="FACE_CONSENT_REQUIRED",
            )

        clean_plate = normalize_plate(plate_number)
        if len(clean_plate) < 4:
            raise BadRequestError("Biển số xe phải có ít nhất 4 ký tự.", code="INVALID_PLATE_NUMBER")

        emb_rel, emb_sha, sample_rel, sample_sha, written_paths = decode_and_store_face_image(
            face_image_base64,
            owner_tag=f"reg_{normalize_phone(phone)[-6:]}",
        )
        vehicle_repo = VehicleRepository()
        biometric_service = FaceBiometricService(audit=self.audit)

        try:
            with begin_immediate(db):
                existing_plate = vehicle_repo.get_active_by_plate(db, clean_plate)
                if existing_plate is not None:
                    if existing_plate.account_id is None:
                        raise ConflictError(
                            "Biển số này đang tồn tại dưới dạng xe vãng lai; vui lòng liên hệ Quản trị viên để xác minh.",
                            code="WALKIN_VEHICLE_CLAIM_REQUIRED",
                        )
                    raise ConflictError(
                        "Biển số xe này đã được đăng ký bởi một tài khoản khác.",
                        code="DUPLICATE_ACTIVE_PLATE",
                    )

                account, role_code = self._create_account_with_profile(
                    db,
                    role_code="user",
                    phone=phone,
                    password=password,
                    full_name=full_name,
                    email=email,
                    actor_account_id=None,
                    actor_role="user",
                    audit_action="USER_REGISTERED_3STEP",
                )

                vehicle = Vehicle(
                    account_id=account.id,
                    plate_number=clean_plate,
                    vehicle_type=vehicle_type,
                    brand=brand.strip() if brand and brand.strip() else None,
                    model=model.strip() if model and model.strip() else None,
                    color=color.strip() if color and color.strip() else None,
                    is_active=1,
                )
                vehicle_repo.add(db, vehicle)
                self.audit.record(
                    db,
                    actor_account_id=account.id,
                    actor_role="user",
                    action="VEHICLE_REGISTERED",
                    entity_type="vehicle",
                    entity_id=vehicle.id,
                    after={"plate_number": clean_plate, "vehicle_type": vehicle_type},
                    ip_address=ip_address,
                )

                face_profile = biometric_service.enroll_with_image_in_tx(
                    db,
                    account_id=account.id,
                    embedding_file_path=emb_rel,
                    embedding_sha256=emb_sha,
                    sample_image_path=sample_rel,
                    sample_image_sha256=sample_sha,
                    capture_source=capture_source,
                    ip_address=ip_address,
                    user_agent=user_agent,
                )

                token, _jti, _exp = create_access_token(account.id, role_code)
                db.refresh(account)
                db.refresh(vehicle)
                db.refresh(face_profile)
                return account, role_code, token, vehicle, face_profile
        except Exception as exc:
            for path in written_paths:
                path.unlink(missing_ok=True)
            if isinstance(exc, IntegrityError):
                raise map_integrity_error(exc) from exc
            raise

    def login(self, db: Session, *, phone: str, password: str) -> tuple[Account, str, str]:
        clean_phone = normalize_phone(phone)
        account = self.repo.get_active_by_phone(db, clean_phone)
        if account is None or not verify_password(account.password_hash, password):
            raise UnauthorizedError("Invalid phone number or password.", code="INVALID_CREDENTIALS")
        if account.status != "active":
            raise ForbiddenError(f"Account is {account.status}.", code="ACCOUNT_INACTIVE")

        role = self.repo.get_role_by_id(db, account.role_id)
        if role is None:
            raise NotFoundError("Assigned role missing.", code="ROLE_NOT_FOUND")
        account_id = account.id
        role_code = role.code
        # End the read transaction opened during password verification before BEGIN IMMEDIATE.
        db.rollback()

        with begin_immediate(db):
            account_locked = self.repo.get_account_by_id(db, account_id)
            assert account_locked is not None
            now_dt = utc_now()
            account_locked.last_login_at = now_dt
            issued_at = now_dt
            if (
                account_locked.token_revoked_before is not None
                and int(issued_at.timestamp()) <= int(account_locked.token_revoked_before.timestamp())
            ):
                issued_at = account_locked.token_revoked_before + timedelta(seconds=1)
            token, _jti, _exp = create_access_token(
                account_locked.id,
                role_code,
                issued_at=issued_at,
            )
            db.flush()
            db.refresh(account_locked)
            return account_locked, role_code, token

    def logout(
        self,
        db: Session,
        *,
        account_id: int,
        jti: str,
        exp_timestamp: int,
    ) -> None:
        expires_at = datetime.fromtimestamp(exp_timestamp, tz=timezone.utc).replace(microsecond=0)
        with begin_immediate(db):
            self.repo.add_revoked_token(
                db,
                jti=jti,
                account_id=account_id,
                expires_at=expires_at,
                revoked_at=utc_now(),
            )

    def change_password(
        self,
        db: Session,
        *,
        account_id: int,
        actor_role: str,
        current_password: str,
        new_password: str,
        current_jti: str | None = None,
        current_exp: int | None = None,
    ) -> None:
        with begin_immediate(db):
            account = self.repo.get_account_by_id(db, account_id)
            if account is None or account.status != "active":
                raise UnauthorizedError("Account is not active.")
            if not verify_password(account.password_hash, current_password):
                raise UnauthorizedError("Current password is incorrect.", code="INVALID_CREDENTIALS")

            now = utc_now()
            account.password_hash = hash_password(new_password)
            account.token_revoked_before = _next_revocation_timestamp(
                now,
                account.token_revoked_before,
            )
            if current_jti is not None and current_exp is not None:
                self.repo.add_revoked_token(
                    db,
                    jti=current_jti,
                    account_id=account.id,
                    expires_at=datetime.fromtimestamp(current_exp, tz=timezone.utc),
                    revoked_at=now,
                )
            self.audit.record(
                db,
                actor_account_id=account.id,
                actor_role=actor_role,
                action="PASSWORD_CHANGED",
                entity_type="account",
                entity_id=account.id,
            )

    def admin_create_operator(
        self,
        db: Session,
        *,
        admin_account_id: int,
        phone: str,
        password: str,
        full_name: str,
        email: str | None = None,
    ) -> tuple[Account, str]:
        try:
            with begin_immediate(db):
                account, role_code = self._create_account_with_profile(
                    db,
                    role_code="operator",
                    phone=phone,
                    password=password,
                    full_name=full_name,
                    email=email,
                    actor_account_id=admin_account_id,
                    actor_role="admin",
                    audit_action="ADMIN_CREATED_OPERATOR",
                )
                db.refresh(account)
                return account, role_code
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def admin_reset_password(
        self,
        db: Session,
        *,
        admin_account_id: int,
        target_account_id: int,
        new_password: str,
        reason: str,
    ) -> Account:
        with begin_immediate(db):
            account = self.repo.get_account_by_id(db, target_account_id)
            if account is None or account.status == "deleted":
                raise NotFoundError("Target account not found.", code="ACCOUNT_NOT_FOUND")
            now = utc_now()
            account.password_hash = hash_password(new_password)
            account.token_revoked_before = _next_revocation_timestamp(
                now,
                account.token_revoked_before,
            )
            self.audit.record(
                db,
                actor_account_id=admin_account_id,
                actor_role="admin",
                action="ADMIN_RESET_PASSWORD",
                entity_type="account",
                entity_id=account.id,
                reason=reason,
            )
            db.flush()
            db.refresh(account)
            return account

    def admin_update_status(
        self,
        db: Session,
        *,
        admin_account_id: int,
        target_account_id: int,
        new_status: str,
        reason: str,
    ) -> tuple[Account, str]:
        if admin_account_id == target_account_id and new_status != "active":
            raise ConflictError(
                "Không được phép khóa, tạm ngưng hoặc xóa chính tài khoản Quản trị viên đang đăng nhập.",
                code="CANNOT_LOCK_SELF_ADMIN",
            )

        with begin_immediate(db):
            account = self.repo.get_account_by_id(db, target_account_id)
            if account is None:
                raise NotFoundError("Target account not found.", code="ACCOUNT_NOT_FOUND")

            role = self.repo.get_role_by_id(db, account.role_id)
            role_code = role.code if role else "user"
            if role_code == "admin" and new_status != "active":
                all_accounts = self.repo.list_accounts(db, limit=500, offset=0)
                other_active_admins = [
                    a
                    for a in all_accounts
                    if a.id != account.id
                    and a.role_id == account.role_id
                    and a.status == "active"
                    and a.deleted_at is None
                ]
                if not other_active_admins:
                    raise ConflictError(
                        "Không thể khóa hoặc xóa Quản trị viên hoạt động cuối cùng của hệ thống.",
                        code="LAST_ACTIVE_ADMIN_PROTECTED",
                    )

            old_status = account.status
            now = utc_now()
            account.status = new_status
            if new_status == "deleted":
                account.deleted_at = now
                account.token_revoked_before = _next_revocation_timestamp(
                    now,
                    account.token_revoked_before,
                )
            elif new_status != "active":
                account.token_revoked_before = _next_revocation_timestamp(
                    now,
                    account.token_revoked_before,
                )

            self.audit.record(
                db,
                actor_account_id=admin_account_id,
                actor_role="admin",
                action="ADMIN_UPDATED_ACCOUNT_STATUS",
                entity_type="account",
                entity_id=account.id,
                before={"status": old_status},
                after={"status": new_status},
                reason=reason,
            )
            db.flush()
            db.refresh(account)
            return account, role_code

    def admin_list_users(self, db: Session, *, limit: int = 100, offset: int = 0) -> list[tuple[Account, str]]:
        accounts = self.repo.list_accounts(db, limit=limit, offset=offset)
        results: list[tuple[Account, str]] = []
        for acc in accounts:
            role = self.repo.get_role_by_id(db, acc.role_id)
            results.append((acc, role.code if role else "user"))
        return results

    def verify_active_token_claims(self, db: Session, *, account_id: int, jti: str, iat_ts: int) -> tuple[Account, str]:
        """Validate account status and durable revocation checks against SQLite."""
        account = self.repo.get_account_by_id(db, account_id)
        if account is None or account.status != "active":
            raise UnauthorizedError("Account is inactive or deleted.", code="ACCOUNT_INACTIVE")
        if self.repo.is_jti_revoked(db, jti):
            raise UnauthorizedError("Access token has been revoked.", code="TOKEN_REVOKED")
        if account.token_revoked_before is not None:
            revoked_ts = int(account.token_revoked_before.timestamp())
            if iat_ts <= revoked_ts:
                raise UnauthorizedError("Session has been revoked.", code="TOKEN_REVOKED")
        role = self.repo.get_role_by_id(db, account.role_id)
        if role is None:
            raise UnauthorizedError("Role not found.", code="ROLE_NOT_FOUND")
        return account, role.code
