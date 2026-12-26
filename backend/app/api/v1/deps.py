"""FastAPI authentication and role-based access control dependencies."""

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import decode_access_token
from app.models.accounts import Account
from app.services.auth_service import AuthService

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class TokenContext:
    """Authenticated request context extracted from a verified, active JWT."""

    account: Account
    role: str
    jti: str
    iat: int
    exp: int


def get_current_token_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> TokenContext:
    """Validate Bearer JWT signature, expiry, account status, and durable revocation."""
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials.strip()
    ):
        raise UnauthorizedError("Missing Bearer access token.", code="MISSING_TOKEN")

    payload = decode_access_token(credentials.credentials.strip())
    try:
        account_id = int(payload["sub"])
        jti = str(payload["jti"])
        iat_ts = int(payload["iat"])
        exp_ts = int(payload["exp"])
    except (KeyError, TypeError, ValueError) as exc:
        raise UnauthorizedError("Invalid token claims.", code="INVALID_TOKEN") from exc

    if not jti:
        raise UnauthorizedError("Invalid token claims.", code="INVALID_TOKEN")

    account, role_code = AuthService().verify_active_token_claims(
        db,
        account_id=account_id,
        jti=jti,
        iat_ts=iat_ts,
    )
    # Detach loaded account and end read transaction so handlers can call begin_immediate(db).
    db.expunge(account)
    db.rollback()
    return TokenContext(
        account=account,
        role=role_code,
        jti=jti,
        iat=iat_ts,
        exp=exp_ts,
    )


def get_current_account(ctx: TokenContext = Depends(get_current_token_context)) -> Account:
    """Return the authenticated active Account model."""
    return ctx.account


def require_roles(*allowed_roles: str) -> Callable[..., TokenContext]:
    """Build a FastAPI dependency enforcing role membership."""

    def _role_guard(ctx: TokenContext = Depends(get_current_token_context)) -> TokenContext:
        if ctx.role not in allowed_roles:
            raise ForbiddenError(
                "Insufficient permissions for this resource.",
                code="FORBIDDEN",
            )
        return ctx

    return _role_guard
