"""Pydantic schemas for parking sessions, payments, transactions, and refunds."""

from datetime import datetime, timezone
import math
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


def compact_alnum(raw: str) -> str:
    """Strip non-alphanumeric chars so bank transfer descriptions remain intact across VietQR/MB Bank."""
    return re.sub(r"[^A-Z0-9]", "", raw.upper())


def build_transfer_content(session_id: int, plate_number: str | None = None) -> str:
    """Build bank-statement-friendly VietQR memo: 'SP<STT 4 digits> <PLATE_NO_PUNCT>'."""
    prefix = f"SP{int(session_id):04d}"
    c_plate = compact_alnum(plate_number) if plate_number else ""
    return f"{prefix} {c_plate}" if c_plate else prefix


def build_locked_transfer_description(
    payment_code: str,
    session_code: str | None = None,
    plate_number: str | None = None,
    *,
    session_id: int | None = None,
) -> str:
    """Build locked VietQR transfer memo preferring 'SP<STT> <BIEN_SO>' when session_id is known."""
    if session_id is not None:
        return build_transfer_content(session_id, plate_number)
    parts = [payment_code.strip().upper()]
    if session_code:
        c_sess = compact_alnum(session_code)
        if c_sess:
            parts.append(c_sess)
    if plate_number:
        c_plate = compact_alnum(plate_number)
        if c_plate:
            parts.append(c_plate)
    return " ".join(parts)


class SessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    session_code: str
    vehicle_id: int
    account_id: int | None
    booking_id: int | None
    slot_id: int
    slot_code: str | None = None
    zone_code: str | None = None
    zone_name: str | None = None
    floor: str | None = None
    pricing_config_id: int
    snapshot_pricing_name: str
    snapshot_base_minutes: int
    snapshot_base_fee_vnd: int
    snapshot_extra_unit_minutes: int
    snapshot_extra_unit_fee_vnd: int
    entry_plate_number: str
    check_in_at: datetime
    check_out_at: datetime | None
    estimated_fee_vnd: int
    final_fee_vnd: int | None
    ticket_type: str = "single"
    duration_minutes: int | None = None
    total_fee_vnd: int | None = None
    status: str
    created_at: datetime
    updated_at: datetime


def to_session_response(
    session: object,
    *,
    slot: object | None = None,
    zone: object | None = None,
    now: datetime | None = None,
) -> SessionResponse:
    """Convert ORM ParkingSession into enriched SessionResponse with slot, duration, ticket type, and fee."""
    resp = SessionResponse.model_validate(session)
    if slot is not None:
        resp.slot_code = getattr(slot, "code", None)
    if zone is not None:
        resp.zone_code = getattr(zone, "code", None)
        resp.zone_name = getattr(zone, "name", None)
        resp.floor = getattr(zone, "floor", None)

    pricing_name_l = (resp.snapshot_pricing_name or "").lower()
    is_monthly = (
        ("tháng" in pricing_name_l or "thang" in pricing_name_l or "monthly" in pricing_name_l)
        and resp.snapshot_base_fee_vnd == 0
        and resp.snapshot_extra_unit_fee_vnd == 0
    )
    resp.ticket_type = "monthly" if is_monthly else "single"

    ref_end = resp.check_out_at or now or datetime.now(timezone.utc)
    start_dt = resp.check_in_at if resp.check_in_at.tzinfo else resp.check_in_at.replace(tzinfo=timezone.utc)
    end_dt = ref_end if ref_end.tzinfo else ref_end.replace(tzinfo=timezone.utc)
    elapsed_seconds = max(0.0, (end_dt - start_dt).total_seconds())
    resp.duration_minutes = max(1, math.ceil(elapsed_seconds / 60.0)) if elapsed_seconds > 0 else 0

    if is_monthly:
        resp.total_fee_vnd = 0
    else:
        resp.total_fee_vnd = resp.final_fee_vnd if resp.final_fee_vnd is not None else resp.estimated_fee_vnd
    return resp


class SessionQuoteResponse(BaseModel):
    session_id: int
    session_code: str
    status: str
    check_in_at: datetime
    quoted_at: datetime
    estimated_fee_vnd: int
    final_fee_vnd: int | None
    paid_sum_vnd: int
    remaining_vnd: int


class PaymentCreateRequest(BaseModel):
    method: str = Field(..., min_length=2, max_length=20)


class PaymentWebhookRequest(BaseModel):
    provider_tx_id: str = Field(..., min_length=1, max_length=120)
    idempotency_key: str = Field(..., min_length=1, max_length=120)
    payment_code: str = Field(..., min_length=1, max_length=60)
    amount_vnd: int = Field(..., ge=0)
    status: Literal["success", "failed"]
    raw_payload: str | None = None


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    payment_code: str
    session_id: int
    account_id: int | None
    amount_vnd: int
    method: str
    qr_payload: str | None
    qr_image_url: str | None = None
    transfer_content: str | None = None
    transfer_description: str | None = None
    amount_locked: bool = True
    session_code: str | None = None
    plate_number: str | None = None
    bank_code: str | None = None
    bank_account_number: str | None = None
    bank_account_name: str | None = None
    status: str
    paid_at: datetime | None
    expires_at: datetime | None
    created_at: datetime
    updated_at: datetime


class SePayWebhookRequest(BaseModel):
    """SePay bank-transfer webhook payload schema."""

    model_config = ConfigDict(extra="allow")

    id: int | str
    gateway: str | None = None
    transactionDate: str | None = None
    accountNumber: str | None = None
    code: str | None = None
    content: str | None = None
    transferType: str = "in"
    transferAmount: int = Field(..., ge=0)
    referenceCode: str | None = None
    description: str | None = None


class SePayWebhookResponse(BaseModel):
    """SePay webhook response contract (HTTP 201 with success=true)."""

    success: bool = True
    ignored: bool = False
    idempotent_replay: bool = False
    payment_code: str | None = None
    payment_status: str | None = None
    session_status: str | None = None
    barrier_command_enqueued: bool = False
    message: str = "OK"


class PaymentTransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    payment_id: int
    provider: str
    provider_tx_id: str | None
    idempotency_key: str
    amount_vnd: int
    tx_type: str
    status: str
    created_at: datetime


class RefundCreateRequest(BaseModel):
    payment_id: int = Field(..., gt=0)
    amount_vnd: int = Field(..., gt=0)
    reason: str = Field(..., min_length=3, max_length=300)


class RefundReviewRequest(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=300)


class RefundResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    refund_code: str
    payment_id: int
    requested_by_account_id: int
    approved_by_account_id: int | None
    amount_vnd: int
    reason: str
    status: str
    processed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PaymentDetailResponse(BaseModel):
    payment: PaymentResponse
    transactions: list[PaymentTransactionResponse]
    refunds: list[RefundResponse]
    idempotent_replay: bool = False
    session_status: str | None = None
    barrier_command_enqueued: bool = False
    barrier_command_id: str | None = None


def to_payment_response(payment: object, *, session: object | None = None) -> PaymentResponse:
    """Convert ORM Payment to PaymentResponse enriched with locked VietQR/bank display metadata."""
    from app.core.config import get_settings

    resp = PaymentResponse.model_validate(payment)
    if resp.qr_payload and resp.qr_payload.startswith(("http://", "https://")):
        resp.qr_image_url = resp.qr_payload
    if session is not None:
        resp.session_code = getattr(session, "session_code", None)
        resp.plate_number = getattr(session, "entry_plate_number", None)
    content = build_transfer_content(resp.session_id, resp.plate_number)
    resp.transfer_content = content
    resp.transfer_description = content
    resp.amount_locked = True
    if resp.method == "qr_bank":
        settings = get_settings()
        resp.bank_code = (settings.BANK_CODE or "MB").strip().upper()
        resp.bank_account_number = settings.BANK_ACCOUNT_NUMBER.strip() or None
        resp.bank_account_name = settings.BANK_ACCOUNT_NAME.strip() or None
    return resp
