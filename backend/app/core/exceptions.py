"""Domain exceptions and SQLite IntegrityError translation helpers."""

from sqlalchemy.exc import IntegrityError


class DomainError(Exception):
    """Base application error mapped to structured HTTP responses."""

    status_code: int = 400
    code: str = "DOMAIN_ERROR"

    def __init__(self, detail: str, code: str | None = None, status_code: int | None = None) -> None:
        super().__init__(detail)
        self.detail = detail
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code


class BadRequestError(DomainError):
    status_code = 400
    code = "BAD_REQUEST"


class UnauthorizedError(DomainError):
    status_code = 401
    code = "UNAUTHORIZED"


class ForbiddenError(DomainError):
    status_code = 403
    code = "FORBIDDEN"


class NotFoundError(DomainError):
    status_code = 404
    code = "NOT_FOUND"


class ConflictError(DomainError):
    status_code = 409
    code = "CONFLICT"


class UnprocessableError(DomainError):
    status_code = 422
    code = "UNPROCESSABLE_ENTITY"


TRIGGER_ERROR_CODES: tuple[str, ...] = (
    "OVERLAPPING_BOOKING",
    "OVERLAPPING_PRICING",
    "PAYMENT_EXCEEDS_SESSION_FEE",
    "REFUND_EXCEEDS_PAID_AMOUNT",
    "PAYMENT_NOT_PAID",
    "FEE_BELOW_PAID_SUM",
    "ESTIMATED_FEE_ONLY_EDITABLE_WHEN_ACTIVE",
    "SESSION_COMPLETED_FEE_IMMUTABLE",
    "AUDIT_LOG_IMMUTABLE",
    "FACE_CONSENT_IMMUTABLE",
)


def map_integrity_error(exc: IntegrityError) -> DomainError:
    """Map SQLite trigger/constraint IntegrityError into a clean DomainError."""
    raw = str(exc.orig) if exc.orig is not None else str(exc)
    for trigger_code in TRIGGER_ERROR_CODES:
        if trigger_code in raw:
            return ConflictError(detail=trigger_code, code=trigger_code)
    if "UNIQUE constraint failed" in raw:
        return ConflictError(detail="Duplicate unique value violates constraint.", code="UNIQUE_CONFLICT")
    if "FOREIGN KEY constraint failed" in raw:
        return ConflictError(detail="Referenced record missing or protected by RESTRICT.", code="FK_CONFLICT")
    if "CHECK constraint failed" in raw:
        return UnprocessableError(detail="Value violates database CHECK constraint.", code="CHECK_FAILED")
    return ConflictError(detail="Database integrity constraint violated.", code="INTEGRITY_CONFLICT")
