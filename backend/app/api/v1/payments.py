"""Payment QR reissue and authenticated webhook settlement endpoints (/api/v1/payments)."""

import hmac
import re

from fastapi import APIRouter, Depends, Header, status
from sqlalchemy.orm import Session

from app.api.v1.deps import TokenContext, require_roles
from app.core.config import get_settings
from app.core.database import begin_immediate, get_db
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, UnauthorizedError
from app.repositories.billing_repo import BillingRepository
from app.repositories.device_repo import MqttOutboxRepository
from app.repositories.operations_repo import SessionRepository
from app.schemas.billing import (
    PaymentDetailResponse,
    PaymentResponse,
    PaymentTransactionResponse,
    PaymentWebhookRequest,
    SePayWebhookRequest,
    SePayWebhookResponse,
    to_payment_response,
)
from app.services.audit_log_service import AuditLogService
from app.services.gate_kiosk_state import gate_kiosk_state
from app.services.payment_service import PaymentService

router = APIRouter(prefix="/payments", tags=["payments"])

MOCK_WEBHOOK_PROVIDERS = frozenset({"mock", "mock_payment"})
PAYMENT_CODE_PATTERN = re.compile(r"(?:^|[^A-Z0-9])(SPAY[A-Z0-9]{6,20}|PAY-?[A-Z0-9]{6,20})(?:[^A-Z0-9]|$)")
SESSION_MEMO_PATTERN = re.compile(r"(?:^|[^A-Z0-9])SP(\d{4,8})(?:[^A-Z0-9]|$)")


def _verify_webhook_authorization(provider: str, provided_secret: str | None) -> None:
    """Enforce environment-gated mock webhooks and constant-time X-Webhook-Secret for real providers."""
    settings = get_settings()
    env = settings.ENVIRONMENT.strip().lower()
    provider_norm = provider.strip().lower()

    if provider_norm in MOCK_WEBHOOK_PROVIDERS:
        if env == "production":
            raise ForbiddenError(
                "Mock payment webhook is disabled in production.",
                code="MOCK_WEBHOOK_FORBIDDEN",
            )
        return

    expected_secret = settings.PAYMENT_WEBHOOK_SECRET.strip()
    if not expected_secret:
        raise ForbiddenError(
            "PAYMENT_WEBHOOK_SECRET is not configured; only mock demo webhooks are permitted in development.",
            code="WEBHOOK_SECRET_NOT_CONFIGURED",
        )
    if not provided_secret or not hmac.compare_digest(provided_secret.strip(), expected_secret):
        raise UnauthorizedError(
            "Missing or invalid X-Webhook-Secret header.",
            code="INVALID_WEBHOOK_SECRET",
        )


def _verify_sepay_authorization(authorization: str | None) -> None:
    """Verify SePay 'Authorization: Apikey <SEPAY_API_KEY>' using constant-time comparison."""
    settings = get_settings()
    expected_key = settings.SEPAY_API_KEY.strip()
    if not expected_key:
        raise ForbiddenError(
            "SEPAY_API_KEY is not configured on backend.",
            code="SEPAY_API_KEY_NOT_CONFIGURED",
        )
    if not authorization:
        raise UnauthorizedError(
            "Missing Authorization header for SePay webhook.",
            code="INVALID_SEPAY_API_KEY",
        )
    parts = authorization.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "apikey":
        raise UnauthorizedError(
            "Authorization header must use 'Apikey <key>' format.",
            code="INVALID_SEPAY_API_KEY",
        )
    provided_key = parts[1].strip()
    if not hmac.compare_digest(provided_key, expected_key):
        raise UnauthorizedError(
            "Invalid SePay API key.",
            code="INVALID_SEPAY_API_KEY",
        )


def _extract_sepay_payment_code(db: Session, body: SePayWebhookRequest) -> str | None:
    """Extract Smart Parking payment_code from legacy (SPAY...) or new (SP<STT> <BIEN_SO>) bank memos."""
    candidates = [body.code, body.content, body.description]
    for raw in candidates:
        if not raw:
            continue
        upper = raw.strip().upper()
        match = PAYMENT_CODE_PATTERN.search(upper)
        if match:
            return match.group(1)
    for raw in candidates:
        if not raw:
            continue
        upper = raw.strip().upper()
        sess_match = SESSION_MEMO_PATTERN.search(upper)
        if sess_match:
            session_id = int(sess_match.group(1))
            payment = BillingRepository().get_latest_payment_for_session(db, session_id)
            if payment is not None:
                return payment.payment_code
    if body.code and body.code.strip():
        return body.code.strip().upper()
    return None


@router.post(
    "/{payment_id}/reissue-qr",
    status_code=status.HTTP_201_CREATED,
    response_model=PaymentResponse,
)
def reissue_payment_qr(
    payment_id: int,
    ctx: TokenContext = Depends(require_roles("user", "admin")),
    db: Session = Depends(get_db),
) -> PaymentResponse:
    payment = PaymentService().reissue_qr(
        db,
        payment_id=payment_id,
        actor_account_id=ctx.account.id,
        actor_role=ctx.role,
    )
    session = SessionRepository().get_by_id(db, payment.session_id)
    return to_payment_response(payment, session=session)


@router.post(
    "/{payment_id}/confirm-demo",
    response_model=PaymentDetailResponse,
)
def confirm_payment_demo(
    payment_id: int,
    ctx: TokenContext = Depends(require_roles("user", "admin")),
    db: Session = Depends(get_db),
) -> PaymentDetailResponse:
    """Local testing endpoint (disabled in production) that settles payment and triggers exit barrier outbox."""
    if get_settings().ENVIRONMENT.strip().lower() == "production":
        raise ForbiddenError(
            "Local demo payment confirmation is disabled in production.",
            code="MOCK_WEBHOOK_FORBIDDEN",
        )
    payment, txs, replayed, session_status, barrier_cmd_id = PaymentService().confirm_demo_payment(
        db,
        payment_id=payment_id,
        actor_account_id=ctx.account.id,
        actor_role=ctx.role,
    )
    session = SessionRepository().get_by_id(db, payment.session_id)
    if payment.status == "paid":
        gate_kiosk_state.mark_session_paid(
            payment.session_id,
            plate_number=session.entry_plate_number if session else None,
            amount_vnd=payment.amount_vnd,
        )
    return PaymentDetailResponse(
        payment=to_payment_response(payment, session=session),
        transactions=[PaymentTransactionResponse.model_validate(tx) for tx in txs],
        refunds=[],
        idempotent_replay=replayed,
        session_status=session_status,
        barrier_command_enqueued=barrier_cmd_id is not None,
        barrier_command_id=barrier_cmd_id,
    )


@router.post(
    "/webhook/sepay",
    status_code=status.HTTP_201_CREATED,
    response_model=SePayWebhookResponse,
)
def sepay_payment_webhook(
    body: SePayWebhookRequest,
    authorization: str | None = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
) -> SePayWebhookResponse:
    """Receive real bank-transfer webhooks from SePay (MB Bank VietQR)."""
    _verify_sepay_authorization(authorization)

    if body.transferType.strip().lower() != "in":
        return SePayWebhookResponse(
            success=True,
            ignored=True,
            message="Ignored non-incoming bank transfer.",
        )

    expected_acc = re.sub(r"\s+", "", get_settings().BANK_ACCOUNT_NUMBER or "")
    received_acc = re.sub(r"\s+", "", body.accountNumber or "")
    if expected_acc and received_acc != expected_acc:
        if db.in_transaction():
            db.rollback()
        with begin_immediate(db):
            AuditLogService().record(
                db,
                actor_account_id=None,
                actor_role="system",
                action="SEPAY_ACCOUNT_MISMATCH",
                entity_type="payment",
                entity_id=f"sepay-{body.id}",
                after={
                    "expected_account": expected_acc,
                    "received_account": received_acc or None,
                    "transfer_amount": body.transferAmount,
                    "content": body.content,
                },
                reason="SePay webhook accountNumber does not match configured BANK_ACCOUNT_NUMBER",
            )
        return SePayWebhookResponse(
            success=True,
            ignored=True,
            message="Ignored transfer for non-matching bank account.",
        )

    payment_code = _extract_sepay_payment_code(db, body)
    if db.in_transaction():
        db.rollback()
    if not payment_code:
        return SePayWebhookResponse(
            success=True,
            ignored=True,
            message="No Smart Parking payment code found in transfer content.",
        )

    try:
        payment, _txs, replayed = PaymentService().process_webhook(
            db,
            provider="sepay",
            provider_tx_id=str(body.id),
            idempotency_key=f"sepay-{body.id}",
            payment_code=payment_code,
            amount_vnd=body.transferAmount,
            status="success",
            raw_payload=body.model_dump_json(),
        )
    except (ConflictError, NotFoundError) as exc:
        if exc.code in ("PAYMENT_NOT_SETTLEABLE", "PAYMENT_NOT_FOUND"):
            if db.in_transaction():
                db.rollback()
            with begin_immediate(db):
                AuditLogService().record(
                    db,
                    actor_account_id=None,
                    actor_role="system",
                    action="SEPAY_UNMATCHED_OR_DUPLICATE_TRANSFER",
                    entity_type="payment",
                    entity_id=f"sepay-{body.id}",
                    after={
                        "payment_code": payment_code,
                        "transfer_amount": body.transferAmount,
                        "error_code": exc.code,
                        "content": body.content,
                    },
                    reason=f"SePay transfer could not settle ({exc.code}); flagged for Admin refund/review",
                )
            return SePayWebhookResponse(
                success=True,
                ignored=True,
                payment_code=payment_code,
                message=f"Ignored & logged for Admin review ({exc.code}).",
            )
        raise

    session = SessionRepository().get_by_id(db, payment.session_id)
    if payment.status == "paid" and not replayed:
        gate_kiosk_state.mark_session_paid(
            payment.session_id,
            plate_number=session.entry_plate_number if session else None,
            amount_vnd=payment.amount_vnd,
        )
    has_barrier_cmd = False
    if session is not None and not replayed and session.status == "paid_waiting_exit":
        outbox_items = MqttOutboxRepository().list_due_for_dispatch(db, payment.updated_at)
        has_barrier_cmd = any(
            f'"session_id": {session.id}' in item.payload_json or f'"session_id":{session.id}' in item.payload_json
            for item in outbox_items
        )
    return SePayWebhookResponse(
        success=True,
        ignored=False,
        idempotent_replay=replayed,
        payment_code=payment.payment_code,
        payment_status=payment.status,
        session_status=session.status if session is not None else None,
        barrier_command_enqueued=has_barrier_cmd,
        message="Idempotent replay accepted." if replayed else "Payment webhook processed.",
    )


@router.post("/webhook/{provider}", response_model=PaymentDetailResponse)
def payment_webhook(
    provider: str,
    body: PaymentWebhookRequest,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    db: Session = Depends(get_db),
) -> PaymentDetailResponse:
    _verify_webhook_authorization(provider, x_webhook_secret)
    payment, txs, replayed = PaymentService().process_webhook(
        db,
        provider=provider,
        provider_tx_id=body.provider_tx_id,
        idempotency_key=body.idempotency_key,
        payment_code=body.payment_code,
        amount_vnd=body.amount_vnd,
        status=body.status,
        raw_payload=body.raw_payload,
    )
    session = SessionRepository().get_by_id(db, payment.session_id)
    if payment.status == "paid":
        gate_kiosk_state.mark_session_paid(
            payment.session_id,
            plate_number=session.entry_plate_number if session else None,
            amount_vnd=payment.amount_vnd,
        )
    barrier_cmd_id = PaymentService().find_exit_barrier_command_id(db, payment.session_id)
    return PaymentDetailResponse(
        payment=to_payment_response(payment, session=session),
        transactions=[PaymentTransactionResponse.model_validate(tx) for tx in txs],
        refunds=[],
        idempotent_replay=replayed,
        session_status=session.status if session is not None else None,
        barrier_command_enqueued=barrier_cmd_id is not None,
        barrier_command_id=barrier_cmd_id,
    )
