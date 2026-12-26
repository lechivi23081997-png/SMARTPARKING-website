"""Refund request and Admin approval service."""

from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import begin_immediate
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, map_integrity_error
from app.core.types import utc_now
from app.models.billing import Refund
from app.repositories.billing_repo import BillingRepository
from app.repositories.operations_repo import SessionRepository
from app.services.audit_log_service import AuditLogService
from app.services.notification_service import NotificationService


class RefundService:
    """Manages refund requests (independent from payments.status) and Admin approvals."""

    def __init__(
        self,
        billing_repo: BillingRepository | None = None,
        session_repo: SessionRepository | None = None,
        audit: AuditLogService | None = None,
        notifications: NotificationService | None = None,
    ) -> None:
        self.billing_repo = billing_repo or BillingRepository()
        self.session_repo = session_repo or SessionRepository()
        self.audit = audit or AuditLogService()
        self.notifications = notifications or NotificationService()

    def create_refund(
        self,
        db: Session,
        *,
        payment_id: int,
        amount_vnd: int,
        reason: str,
        actor_account_id: int,
        actor_role: str,
    ) -> Refund:
        if actor_role == "operator":
            raise ForbiddenError("Operator cannot create refund requests.", code="FORBIDDEN")
        try:
            with begin_immediate(db):
                payment = self.billing_repo.get_payment_by_id(db, payment_id)
                if payment is None:
                    raise NotFoundError("Payment not found.", code="PAYMENT_NOT_FOUND")
                session = self.session_repo.get_by_id(db, payment.session_id)
                assert session is not None
                if actor_role == "user" and session.account_id != actor_account_id:
                    raise ForbiddenError("Cannot request refund for another user's payment.", code="FORBIDDEN")
                if payment.status != "paid":
                    raise ConflictError(
                        "Refunds can only be requested for paid payments.",
                        code="PAYMENT_NOT_PAID",
                    )

                refund = Refund(
                    refund_code=f"RF-{uuid4().hex[:10].upper()}",
                    payment_id=payment.id,
                    requested_by_account_id=actor_account_id,
                    amount_vnd=amount_vnd,
                    reason=reason.strip(),
                    status="requested",
                )
                self.billing_repo.add_refund(db, refund)
                self.audit.record(
                    db,
                    actor_account_id=actor_account_id,
                    actor_role=actor_role,
                    action="REFUND_REQUESTED",
                    entity_type="refund",
                    entity_id=refund.id,
                    after={
                        "refund_code": refund.refund_code,
                        "payment_id": payment.id,
                        "amount_vnd": amount_vnd,
                    },
                    reason=refund.reason,
                )
                db.refresh(refund)
                return refund
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def admin_review_refund(
        self,
        db: Session,
        *,
        refund_id: int,
        admin_account_id: int,
        approve: bool,
        note: str | None = None,
    ) -> Refund:
        try:
            with begin_immediate(db):
                refund = self.billing_repo.get_refund_by_id(db, refund_id)
                if refund is None:
                    raise NotFoundError("Refund request not found.", code="REFUND_NOT_FOUND")
                if refund.status != "requested":
                    raise ConflictError(
                        f"Refund in status {refund.status!r} has already been processed.",
                        code="REFUND_ALREADY_PROCESSED",
                    )

                old_status = refund.status
                refund.approved_by_account_id = admin_account_id
                refund.processed_at = utc_now()
                refund.status = "completed" if approve else "rejected"
                db.flush()

                self.audit.record(
                    db,
                    actor_account_id=admin_account_id,
                    actor_role="admin",
                    action="REFUND_APPROVED" if approve else "REFUND_REJECTED",
                    entity_type="refund",
                    entity_id=refund.id,
                    before={"status": old_status},
                    after={"status": refund.status, "amount_vnd": refund.amount_vnd},
                    reason=note.strip() if note and note.strip() else refund.reason,
                )
                self.notifications.notify(
                    db,
                    account_id=refund.requested_by_account_id,
                    category="payment",
                    title=f"Yêu cầu hoàn tiền đã {refund.status}",
                    message=f"Yêu cầu hoàn tiền {refund.refund_code} ({refund.amount_vnd} VND): {refund.status}.",
                    reference_type="refund",
                    reference_id=refund.id,
                )
                db.refresh(refund)
                return refund
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc
