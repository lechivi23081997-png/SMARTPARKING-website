"""Authentication endpoints (/api/v1/auth)."""

from collections import deque
import threading
import time

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.v1.deps import TokenContext, get_current_token_context
from app.core.config import get_settings
from app.core.database import get_db
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.models.accounts import Account
from app.schemas.auth import (
    AccountPublic,
    CompleteRegisterRequest,
    CompleteRegisterResponse,
    LoginRequest,
    MessageResponse,
    RegisterRequest,
    TokenResponse,
)
from app.schemas.biometric import FaceProfileResponse
from app.schemas.vehicle import VehicleResponse
from app.services.auth_service import AuthService, normalize_phone

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRateLimiter:
    """Lightweight in-memory sliding-window rate limiter for failed login attempts."""

    def __init__(self, max_failed_attempts: int = 10, window_seconds: float = 60.0) -> None:
        self.max_failed_attempts = max_failed_attempts
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._attempts: dict[str, deque[float]] = {}

    def _prune(self, key: str, now: float) -> deque[float]:
        bucket = self._attempts.get(key)
        if bucket is None:
            bucket = deque()
            self._attempts[key] = bucket
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        return bucket

    def check_allowed(self, keys: tuple[str, ...]) -> int | None:
        """Return retry-after seconds if any key exceeded max failed attempts, else None."""
        now = time.monotonic()
        with self._lock:
            for key in keys:
                bucket = self._prune(key, now)
                if len(bucket) >= self.max_failed_attempts:
                    retry_after = max(1, int(self.window_seconds - (now - bucket[0])) + 1)
                    return retry_after
            return None

    def record_failure(self, keys: tuple[str, ...]) -> None:
        now = time.monotonic()
        with self._lock:
            for key in keys:
                bucket = self._prune(key, now)
                bucket.append(now)

    def clear_key(self, key: str) -> None:
        with self._lock:
            self._attempts.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._attempts.clear()


_login_rate_limiter = LoginRateLimiter(max_failed_attempts=10, window_seconds=60.0)


def reset_login_rate_limiter() -> None:
    """Reset in-memory login failure counters (used by automated tests)."""
    _login_rate_limiter.reset()


def _extract_client_ip(request: Request) -> str:
    """Extract client IP prioritizing trusted Cloudflare/Nginx headers (never trusting spoofable X-Forwarded-For)."""
    cf_ip = request.headers.get("cf-connecting-ip", "").strip()
    if cf_ip:
        return cf_ip
    real_ip = request.headers.get("x-real-ip", "").strip()
    if real_ip:
        return real_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _to_account_public(account: Account, role_code: str) -> AccountPublic:
    return AccountPublic(
        id=account.id,
        phone=account.phone,
        email=account.email,
        role=role_code,
        status=account.status,
        last_login_at=account.last_login_at,
        created_at=account.created_at,
    )


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=TokenResponse)
def register(
    body: RegisterRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    account, role_code, token = AuthService().register_user(
        db,
        phone=body.phone,
        password=body.password,
        full_name=body.full_name,
        email=body.email,
        requested_role=body.role,
    )
    return TokenResponse(
        access_token=token,
        expires_in=get_settings().JWT_EXPIRE_HOURS * 3600,
        account=_to_account_public(account, role_code),
    )


@router.post(
    "/register-complete",
    status_code=status.HTTP_201_CREATED,
    response_model=CompleteRegisterResponse,
)
def register_complete(
    body: CompleteRegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> CompleteRegisterResponse:
    """Complete mandatory 3-step User registration (Profile + 1 Vehicle + Face Verification)."""
    account, role_code, token, vehicle, face_profile = AuthService().register_user_complete(
        db,
        phone=body.phone,
        password=body.password,
        full_name=body.full_name,
        email=body.email,
        requested_role=body.role,
        plate_number=body.plate_number,
        vehicle_type=body.vehicle_type,
        brand=body.brand,
        model=body.model,
        color=body.color,
        face_consent_accepted=body.face_consent_accepted,
        face_image_base64=body.face_image_base64,
        capture_source=body.capture_source,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    return CompleteRegisterResponse(
        access_token=token,
        expires_in=get_settings().JWT_EXPIRE_HOURS * 3600,
        account=_to_account_public(account, role_code),
        vehicle=VehicleResponse.model_validate(vehicle),
        face_profile=FaceProfileResponse.model_validate(face_profile),
    )


@router.post("/login", response_model=TokenResponse)
def login(
    body: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    client_ip = _extract_client_ip(request)
    normalized_phone = normalize_phone(body.phone) or body.phone.strip()
    ip_key = f"ip:{client_ip}"
    phone_key = f"phone:{normalized_phone}"
    rate_keys = (ip_key, phone_key)

    retry_after = _login_rate_limiter.check_allowed(rate_keys)
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Quá nhiều lần đăng nhập thất bại. Vui lòng thử lại sau 1 phút.",
            headers={"Retry-After": str(retry_after)},
        )

    try:
        account, role_code, token = AuthService().login(
            db,
            phone=body.phone,
            password=body.password,
        )
    except (UnauthorizedError, ForbiddenError):
        _login_rate_limiter.record_failure(rate_keys)
        raise

    _login_rate_limiter.clear_key(phone_key)
    return TokenResponse(
        access_token=token,
        expires_in=get_settings().JWT_EXPIRE_HOURS * 3600,
        account=_to_account_public(account, role_code),
    )


@router.post("/logout", response_model=MessageResponse)
def logout(
    ctx: TokenContext = Depends(get_current_token_context),
    db: Session = Depends(get_db),
) -> MessageResponse:
    AuthService().logout(
        db,
        account_id=ctx.account.id,
        jti=ctx.jti,
        exp_timestamp=ctx.exp,
    )
    return MessageResponse(message="Logged out successfully.")
