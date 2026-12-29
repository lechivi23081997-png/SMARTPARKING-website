"""Payment creation, QR reissue, idempotent webhook processing, and Admin inspection service."""

from datetime import datetime, timedelta, timezone
import json
from urllib.parse import quote
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import begin_immediate
from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnprocessableError,
    map_integrity_error,
)
from app.core.types import utc_now
from app.models.billing import Payment, PaymentTransaction
from app.models.devices import GateEvent, MqttOutbox
from app.repositories.billing_repo import BillingRepository
from app.repositories.device_repo import DeviceRepository, GateEventRepository, MqttOutboxRepository
from app.repositories.operations_repo import SessionRepository
from app.schemas.billing import build_transfer_content
from app.services.audit_log_service import AuditLogService
from app.services.gate_kiosk_state import gate_kiosk_state
from app.services.notification_service import NotificationService
from app.services.parking_session_service import ParkingSessionService


def _generate_payment_code() -> str:
    """Generate an alphanumeric transfer code without punctuation so banks/SePay do not strip it."""
    return f"SPAY{uuid4().hex[:8].upper()}"


def _build_qr_payload(
    method: str,
    payment_code: str,
    amount_vnd: int,
    *,
    session_id: int | None = None,
    session_code: str | None = None,
    plate_number: str | None = None,
) -> str:
    """Build dynamic VietQR image URL locking exact amount and SP<STT> <BIEN_SO> transfer content."""
    transfer_desc = (
        build_transfer_content(session_id, plate_number)
        if session_id is not None
        else payment_code
    )
    if method == "qr_bank":
        settings = get_settings()
        acc = settings.BANK_ACCOUNT_NUMBER.strip()
        bank = (settings.BANK_CODE or "MB").strip().upper()
        if acc:
            return (
                f"https://qr.sepay.vn/img?acc={quote(acc, safe='')}"
                f"&bank={quote(bank, safe='')}"
                f"&amount={amount_vnd}"
                f"&des={quote(transfer_desc, safe='')}"
            )
        return f"VIETQR|SMARTPARKING|{transfer_desc}|{amount_vnd}"
    return f"MOCKQR|SMARTPARKING|{transfer_desc}|{amount_vnd}"


class PaymentService:
    """Manages MVP payments (qr_bank and mock), idempotent webhooks, and session settlement."""

    QR_EXPIRE_MINUTES = 15

    def __init__(
        self,
        billing_repo: BillingRepository | None = None,
        session_repo: SessionRepository | None = None,
        session_service: ParkingSessionService | None = None,
        device_repo: DeviceRepository | None = None,
        event_repo: GateEventRepository | None = None,
        outbox_repo: MqttOutboxRepository | None = None,
        audit: AuditLogService | None = None,
        notifications: NotificationService | None = None,
    ) -> None:
        self.billing_repo = billing_repo or BillingRepository()
        self.session_repo = session_repo or SessionRepository()
        self.session_service = session_service or ParkingSessionService()
        self.device_repo = device_repo or DeviceRepository()
        self.event_repo = event_repo or GateEventRepository()
        self.outbox_repo = outbox_repo or MqttOutboxRepository()
        self.audit = audit or AuditLogService()
        self.notifications = notifications or NotificationService()

    def create_payment(
        self,
        db: Session,
        *,
        session_id: int,
        method: str,
        actor_account_id: int,
        actor_role: str,
        now: datetime | None = None,
    ) -> Payment:
        if method not in ("qr_bank", "mock"):
            raise UnprocessableError(
                f"Payment method {method!r} is not supported in MVP (allowed: qr_bank, mock).",
                code="PAYMENT_METHOD_NOT_SUPPORTED_IN_MVP",
            )
        if actor_role == "operator":
            raise ForbiddenError(
                "Operator cannot initiate or confirm customer payments.",
                code="OPERATOR_PAYMENT_FORBIDDEN",
            )

        now_dt = (
            now.astimezone(timezone.utc).replace(microsecond=0)
            if now is not None and now.tzinfo is not None
            else (now.replace(tzinfo=timezone.utc, microsecond=0) if now is not None else utc_now())
        )
        db_method = "qr_bank" if method == "qr_bank" else "manual"

        try:
            with begin_immediate(db):
                session = self.session_repo.get_by_id(db, session_id)
                if session is None:
                    raise NotFoundError("Parking session not found.", code="SESSION_NOT_FOUND")
                if actor_role == "user" and session.account_id != actor_account_id:
                    raise ForbiddenError("Cannot pay for another user's session.", code="FORBIDDEN")
                if session.status in ("completed", "cancelled"):
                    raise ConflictError(
                        f"Session in status {session.status!r} cannot accept payments.",
                        code="SESSION_CLOSED",
                    )

                paid_sum = self.billing_repo.get_paid_sum_for_session(db, session.id)
                if session.status == "active":
                    computed = self.session_service.calculate_session_fee(session, now_dt)
                    session.estimated_fee_vnd = max(session.estimated_fee_vnd, computed, paid_sum)
                    target_fee = session.estimated_fee_vnd
                elif session.status == "paid_waiting_exit":
                    # Extra fee accrued after prepayment if vehicle stayed past prepaid bracket.
                    computed = self.session_service.calculate_session_fee(session, now_dt)
                    if computed > session.estimated_fee_vnd:
                        session.status = "active"
                        db.flush()
                        session.estimated_fee_vnd = computed
                        db.flush()
                    target_fee = max(session.estimated_fee_vnd, computed)
                else:
                    target_fee = (
                        session.final_fee_vnd
                        if session.final_fee_vnd is not None
                        else session.estimated_fee_vnd
                    )

                remaining = target_fee - paid_sum
                if remaining <= 0:
                    raise ConflictError(
                        "No remaining balance due for this session.",
                        code="SESSION_ALREADY_PAID",
                    )

                payment_code = _generate_payment_code()
                qr_payload = _build_qr_payload(
                    method,
                    payment_code,
                    remaining,
                    session_id=session.id,
                    session_code=session.session_code,
                    plate_number=session.entry_plate_number,
                )
                payment = Payment(
                    payment_code=payment_code,
                    session_id=session.id,
                    account_id=session.account_id,
                    amount_vnd=remaining,
                    method=db_method,
                    qr_payload=qr_payload,
                    status="pending",
                    expires_at=now_dt + timedelta(minutes=self.QR_EXPIRE_MINUTES),
                )
                self.billing_repo.add_payment(db, payment)
                self.audit.record(
                    db,
                    actor_account_id=actor_account_id,
                    actor_role=actor_role,
                    action="PAYMENT_CREATED",
                    entity_type="payment",
                    entity_id=payment.id,
                    after={
                        "payment_code": payment.payment_code,
                        "session_id": session.id,
                        "amount_vnd": remaining,
                        "api_method": method,
                        "db_method": db_method,
                    },
                )
                db.refresh(payment)
                return payment
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def reissue_qr(
        self,
        db: Session,
        *,
        payment_id: int,
        actor_account_id: int,
        actor_role: str,
        now: datetime | None = None,
    ) -> Payment:
        if actor_role == "operator":
            raise ForbiddenError("Operator cannot reissue payment QR.", code="FORBIDDEN")
        now_dt = (
            now.astimezone(timezone.utc).replace(microsecond=0)
            if now is not None and now.tzinfo is not None
            else (now.replace(tzinfo=timezone.utc, microsecond=0) if now is not None else utc_now())
        )
        try:
            with begin_immediate(db):
                old_payment = self.billing_repo.get_payment_by_id(db, payment_id)
                if old_payment is None:
                    raise NotFoundError("Payment invoice not found.", code="PAYMENT_NOT_FOUND")
                session = self.session_repo.get_by_id(db, old_payment.session_id)
                assert session is not None
                if actor_role == "user" and session.account_id != actor_account_id:
                    raise ForbiddenError("Cannot reissue another user's payment.", code="FORBIDDEN")

                if old_payment.status == "pending":
                    if old_payment.expires_at is not None and old_payment.expires_at <= now_dt:
                        old_payment.status = "expired"
                        db.flush()
                    else:
                        raise ConflictError(
                            "Existing payment invoice has not expired yet.",
                            code="PAYMENT_NOT_EXPIRED",
                        )
                elif old_payment.status != "expired":
                    raise ConflictError(
                        f"Cannot reissue QR for payment in status {old_payment.status!r}.",
                        code="PAYMENT_NOT_EXPIRED",
                    )

                new_code = _generate_payment_code()
                api_method = "qr_bank" if old_payment.method == "qr_bank" else "mock"
                new_payment = Payment(
                    payment_code=new_code,
                    session_id=session.id,
                    account_id=session.account_id,
                    amount_vnd=old_payment.amount_vnd,
                    method=old_payment.method,
                    qr_payload=_build_qr_payload(
                        api_method,
                        new_code,
                        old_payment.amount_vnd,
                        session_id=session.id,
                        session_code=session.session_code,
                        plate_number=session.entry_plate_number,
                    ),
                    status="pending",
                    expires_at=now_dt + timedelta(minutes=self.QR_EXPIRE_MINUTES),
                )
                self.billing_repo.add_payment(db, new_payment)
                self.audit.record(
                    db,
                    actor_account_id=actor_account_id,
                    actor_role=actor_role,
                    action="PAYMENT_QR_REISSUED",
                    entity_type="payment",
                    entity_id=new_payment.id,
                    before={"expired_payment_id": old_payment.id},
                    after={"new_payment_code": new_code, "amount_vnd": new_payment.amount_vnd},
                )
                db.refresh(new_payment)
                return new_payment
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def process_webhook(
        self,
        db: Session,
        *,
        provider: str,
        provider_tx_id: str,
        idempotency_key: str,
        payment_code: str,
        amount_vnd: int,
        status: str,
        raw_payload: str | None = None,
        now: datetime | None = None,
    ) -> tuple[Payment, list[PaymentTransaction], bool]:
        now_dt = (
            now.astimezone(timezone.utc).replace(microsecond=0)
            if now is not None and now.tzinfo is not None
            else (now.replace(tzinfo=timezone.utc, microsecond=0) if now is not None else utc_now())
        )
        try:
            with begin_immediate(db):
                existing_tx = self.billing_repo.get_transaction_by_idempotency_key(db, idempotency_key)
                if existing_tx is not None:
                    payment = self.billing_repo.get_payment_by_id(db, existing_tx.payment_id)
                    assert payment is not None
                    txs = self.billing_repo.list_transactions_for_payment(db, payment.id)
                    return payment, txs, True

                payment = self.billing_repo.get_payment_by_code(db, payment_code)
                if payment is None:
                    raise NotFoundError("Payment invoice not found.", code="PAYMENT_NOT_FOUND")
                if payment.status in ("expired", "cancelled", "paid"):
                    raise ConflictError(
                        f"Payment invoice is already {payment.status!r} and cannot accept settlement.",
                        code="PAYMENT_NOT_SETTLEABLE",
                    )

                tx = PaymentTransaction(
                    payment_id=payment.id,
                    provider=provider.strip(),
                    provider_tx_id=provider_tx_id.strip(),
                    idempotency_key=idempotency_key.strip(),
                    amount_vnd=amount_vnd,
                    tx_type="webhook",
                    status="success" if status == "success" else "failed",
                    raw_response_json=raw_payload,
                )
                self.billing_repo.add_transaction(db, tx)

                session = self.session_repo.get_by_id(db, payment.session_id)
                assert session is not None

                if status == "success":
                    if amount_vnd != payment.amount_vnd:
                        self.audit.record(
                            db,
                            actor_account_id=None,
                            actor_role="system",
                            action="PAYMENT_AMOUNT_MISMATCH",
                            entity_type="payment",
                            entity_id=payment.id,
                            before={"expected_amount_vnd": payment.amount_vnd},
                            after={"received_amount_vnd": amount_vnd, "provider": provider},
                            reason="Webhook transfer amount mismatched invoice amount; Admin review required",
                        )
                    else:
                        payment.status = "paid"
                        payment.paid_at = now_dt
                        db.flush()

                        paid_sum = self.billing_repo.get_paid_sum_for_session(db, session.id)
                        transitioned_to_waiting_exit = False
                        if session.status == "active" and paid_sum >= session.estimated_fee_vnd:
                            # Mark paid_waiting_exit; do NOT release slot until exit sensor confirms!
                            session.status = "paid_waiting_exit"
                            transitioned_to_waiting_exit = True
                        elif (
                            session.status == "exited_unpaid"
                            and session.final_fee_vnd is not None
                            and paid_sum >= session.final_fee_vnd
                        ):
                            session.status = "completed"

                        self.audit.record(
                            db,
                            actor_account_id=None,
                            actor_role="system",
                            action="PAYMENT_SETTLED",
                            entity_type="payment",
                            entity_id=payment.id,
                            after={
                                "payment_code": payment.payment_code,
                                "session_id": session.id,
                                "session_status": session.status,
                                "paid_sum_vnd": paid_sum,
                            },
                        )

                        kiosk_snap = gate_kiosk_state.snapshot_raw()
                        waiting_at_exit_kiosk = (
                            kiosk_snap.get("session_id") == session.id
                            and kiosk_snap.get("status") == "waiting_payment"
                        )
                        if transitioned_to_waiting_exit and waiting_at_exit_kiosk:
                            exit_barrier = self.device_repo.get_active_exit_barrier(db)
                            if exit_barrier is not None:
                                gate_event = GateEvent(
                                    device_id=exit_barrier.id,
                                    device_event_id=f"PAYOPEN-{payment.payment_code}-{uuid4().hex[:6].upper()}",
                                    session_id=session.id,
                                    operator_account_id=None,
                                    lane_direction="out",
                                    event_type="barrier_open_commanded",
                                    detected_plate=session.entry_plate_number,
                                    sensor_confirmed=0,
                                    payload_json=json.dumps(
                                        {
                                            "trigger": "payment_settled",
                                            "payment_code": payment.payment_code,
                                            "provider": provider,
                                        },
                                        ensure_ascii=False,
                                    ),
                                    occurred_at=now_dt,
                                )
                                self.event_repo.add_event(db, gate_event)

                                command_id = f"CMD-{uuid4().hex[:12].upper()}"
                                topic = (
                                    exit_barrier.mqtt_topic
                                    or f"smartparking/devices/{exit_barrier.device_code}/commands"
                                )
                                cmd = MqttOutbox(
                                    command_id=command_id,
                                    device_id=exit_barrier.id,
                                    gate_event_id=gate_event.id,
                                    topic=topic,
                                    payload_json=json.dumps(
                                        {
                                            "command_id": command_id,
                                            "action": "open_barrier",
                                            "lane_direction": "out",
                                            "device_id": exit_barrier.id,
                                            "gate_event_id": gate_event.id,
                                            "session_id": session.id,
                                            "reason": f"Auto-open after payment {payment.payment_code}",
                                        },
                                        ensure_ascii=False,
                                    ),
                                    status="pending",
                                    retry_count=0,
                                    max_retries=3,
                                )
                                self.outbox_repo.add_command(db, cmd)
                                self.audit.record(
                                    db,
                                    actor_account_id=None,
                                    actor_role="system",
                                    action="EXIT_BARRIER_AUTO_COMMANDED",
                                    entity_type="mqtt_outbox",
                                    entity_id=cmd.id,
                                    after={
                                        "command_id": command_id,
                                        "device_id": exit_barrier.id,
                                        "device_code": exit_barrier.device_code,
                                        "session_id": session.id,
                                        "payment_code": payment.payment_code,
                                    },
                                    reason="Auto-enqueued exit barrier open command after verified payment",
                                )

                        if session.account_id is not None:
                            self.notifications.notify(
                                db,
                                account_id=session.account_id,
                                category="payment",
                                title="Thanh toán thành công",
                                message=f"Hóa đơn {payment.payment_code} ({amount_vnd} VND) đã được xác nhận.",
                                reference_type="payment",
                                reference_id=payment.id,
                            )
                else:
                    payment.status = "failed"
                    self.audit.record(
                        db,
                        actor_account_id=None,
                        actor_role="system",
                        action="PAYMENT_FAILED",
                        entity_type="payment",
                        entity_id=payment.id,
                        after={"provider": provider, "provider_tx_id": provider_tx_id},
                    )

                db.flush()
                db.refresh(payment)
                txs = self.billing_repo.list_transactions_for_payment(db, payment.id)
                return payment, txs, False
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def confirm_demo_payment(
        self,
        db: Session,
        *,
        payment_id: int,
        actor_account_id: int,
        actor_role: str,
    ) -> tuple[Payment, list[PaymentTransaction], bool, str | None, str | None]:
        """Confirm a pending invoice locally (non-production) and enqueue exit barrier command."""
        if actor_role == "operator":
            raise ForbiddenError(
                "Operator cannot confirm customer payments.",
                code="OPERATOR_PAYMENT_FORBIDDEN",
            )
        payment = self.billing_repo.get_payment_by_id(db, payment_id)
        if payment is None:
            raise NotFoundError("Payment invoice not found.", code="PAYMENT_NOT_FOUND")
        session = self.session_repo.get_by_id(db, payment.session_id)
        if session is None:
            raise NotFoundError("Parking session not found.", code="SESSION_NOT_FOUND")
        if actor_role == "user" and session.account_id != actor_account_id:
            raise ForbiddenError("Cannot confirm another user's payment.", code="FORBIDDEN")

        payment_code = payment.payment_code
        amount_vnd = payment.amount_vnd
        session_id = session.id
        db.rollback()

        settled, txs, replayed = self.process_webhook(
            db,
            provider="mock_payment",
            provider_tx_id=f"DEMO-{payment_code}",
            idempotency_key=f"demo-confirm-{payment_id}",
            payment_code=payment_code,
            amount_vnd=amount_vnd,
            status="success",
            raw_payload=json.dumps({"demo_confirmed_by": actor_account_id}),
        )
        updated_session = self.session_repo.get_by_id(db, session_id)
        barrier_cmd_id = self.find_exit_barrier_command_id(db, session_id)
        return (
            settled,
            txs,
            replayed,
            updated_session.status if updated_session else None,
            barrier_cmd_id,
        )

    def find_exit_barrier_command_id(self, db: Session, session_id: int) -> str | None:
        """Return latest MqttOutbox command_id queued for an exit barrier on the given session."""
        from sqlalchemy import select

        rows = list(db.scalars(select(MqttOutbox).order_by(MqttOutbox.id.desc()).limit(50)))
        needle_spaced = f'"session_id": {session_id}'
        needle_compact = f'"session_id":{session_id}'
        for item in rows:
            if needle_spaced in item.payload_json or needle_compact in item.payload_json:
                return item.command_id
        return None

    def admin_list_payments(
        self,
        db: Session,
        *,
        status: str | None = None,
        limit: int = 100,
    ) -> list[Payment]:
        return self.billing_repo.list_payments(db, status=status, limit=limit)

    def admin_get_payment_detail(
        self,
        db: Session,
        payment_id: int,
    ) -> tuple[Payment, list[PaymentTransaction], list]:
        payment = self.billing_repo.get_payment_by_id(db, payment_id)
        if payment is None:
            raise NotFoundError("Payment not found.", code="PAYMENT_NOT_FOUND")
        txs = self.billing_repo.list_transactions_for_payment(db, payment.id)
        refunds = self.billing_repo.list_refunds_for_payment(db, payment.id)
        return payment, txs, refunds
