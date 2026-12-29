"""Argon2id password hashing, 24-hour JWT access tokens, and HMAC signed URL helpers."""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import time
from typing import Any
from uuid import uuid4

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerifyMismatchError
import jwt

from app.core.config import INSECURE_JWT_PLACEHOLDERS, get_settings
from app.core.exceptions import UnauthorizedError
from app.core.types import utc_now

_password_hasher = PasswordHasher(type=Type.ID)


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(password_hash: str, plain_password: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return bool(_password_hasher.verify(password_hash, plain_password))
    except (VerifyMismatchError, InvalidHashError):
        return False


def _require_jwt_secret() -> str:
    settings = get_settings()
    secret = settings.JWT_SECRET_KEY.strip()
    if not secret:
        raise RuntimeError("JWT_SECRET_KEY is not configured in environment.")
    if settings.ENVIRONMENT.strip().lower() == "production":
        if len(secret) < 32 or any(marker in secret.lower() for marker in INSECURE_JWT_PLACEHOLDERS):
            raise RuntimeError(
                "JWT_SECRET_KEY in production must be at least 32 characters and non-placeholder."
            )
    return secret


def create_access_token(
    account_id: int,
    role_code: str,
    *,
    issued_at: datetime | None = None,
) -> tuple[str, str, datetime]:
    """Issue a 24-hour JWT access token (no refresh token). Returns (token, jti, expires_at)."""
    settings = get_settings()
    iat_dt = (issued_at or utc_now()).astimezone(timezone.utc).replace(microsecond=0)
    exp_dt = iat_dt + timedelta(hours=settings.JWT_EXPIRE_HOURS)
    jti = uuid4().hex

    payload: dict[str, Any] = {
        "sub": str(account_id),
        "role": role_code,
        "jti": jti,
        "iat": int(iat_dt.timestamp()),
        "exp": int(exp_dt.timestamp()),
    }
    token = jwt.encode(payload, _require_jwt_secret(), algorithm=settings.JWT_ALGORITHM)
    return token, jti, exp_dt


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT access token."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            _require_jwt_secret(),
            algorithms=[settings.JWT_ALGORITHM],
            options={
                "require": ["sub", "role", "jti", "iat", "exp"],
                "verify_iat": False,
            },
        )
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedError("Access token has expired.", code="TOKEN_EXPIRED") from exc
    except jwt.InvalidTokenError as exc:
        raise UnauthorizedError("Invalid access token.", code="INVALID_TOKEN") from exc

    if not isinstance(payload, dict):
        raise UnauthorizedError("Invalid token payload.", code="INVALID_TOKEN")
    try:
        iat_val = int(payload["iat"])
    except (TypeError, ValueError) as exc:
        raise UnauthorizedError("Invalid access token.", code="INVALID_TOKEN") from exc
    if iat_val > int(utc_now().timestamp()) + 10:
        raise UnauthorizedError("Invalid access token.", code="INVALID_TOKEN")
    return payload


def sign_snapshot_filename(filename: str, *, ttl_seconds: int = 600) -> tuple[int, str]:
    """Generate a short-lived HMAC-SHA256 signature for a gate snapshot filename."""
    now_ts = int(time.time())
    # Align expiry to 60s buckets so repeated polls within the same minute produce identical cacheable URLs.
    exp_ts = ((now_ts // 60) * 60) + max(60, int(ttl_seconds))
    secret = _require_jwt_secret().encode("utf-8")
    msg = f"snapshot:{filename}:{exp_ts}".encode("utf-8")
    sig = hmac.new(secret, msg, hashlib.sha256).hexdigest()[:32]
    return exp_ts, sig


def verify_snapshot_signature(filename: str, exp_ts: int, sig: str) -> bool:
    """Verify a gate snapshot HMAC-SHA256 signature and expiry timestamp."""
    if not sig or not filename or exp_ts < int(time.time()):
        return False
    try:
        secret = _require_jwt_secret().encode("utf-8")
    except RuntimeError:
        return False
    msg = f"snapshot:{filename}:{exp_ts}".encode("utf-8")
    expected = hmac.new(secret, msg, hashlib.sha256).hexdigest()[:32]
    return hmac.compare_digest(expected, sig.strip())
