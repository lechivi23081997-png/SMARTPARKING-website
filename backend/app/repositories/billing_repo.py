"""Repository for payments, payment_transactions, and refunds."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.billing import Payment, PaymentTransaction, Refund


class BillingRepository:
    """Data access helpers for billing invoices, idempotent gateway txs, and refunds."""

    def add_payment(self, db: Session, payment: Payment) -> Payment:
        db.add(payment)
        db.flush()
        return payment

    def get_payment_by_id(self, db: Session, payment_id: int) -> Payment | None:
        return db.get(Payment, payment_id)

    def get_payment_by_code(self, db: Session, payment_code: str) -> Payment | None:
        return db.scalar(select(Payment).where(Payment.payment_code == payment_code))

    def get_latest_payment_for_session(self, db: Session, session_id: int) -> Payment | None:
        """Resolve latest pending (or fallback paid for idempotent replay) payment for SP<STT> webhook matching."""
        pending = db.scalar(
            select(Payment)
            .where(Payment.session_id == session_id, Payment.status == "pending")
            .order_by(Payment.id.desc())
            .limit(1)
        )
        if pending is not None:
            return pending
        return db.scalar(
            select(Payment)
            .where(Payment.session_id == session_id, Payment.status == "paid")
            .order_by(Payment.id.desc())
            .limit(1)
        )

    def list_payments(
        self,
        db: Session,
        *,
        status: str | None = None,
        limit: int = 100,
    ) -> list[Payment]:
        stmt = select(Payment)
        if status is not None:
            stmt = stmt.where(Payment.status == status)
        stmt = stmt.order_by(Payment.created_at.desc(), Payment.id.desc()).limit(limit)
        return list(db.scalars(stmt))

    def get_paid_sum_for_session(self, db: Session, session_id: int) -> int:
        val = db.scalar(
            select(func.coalesce(func.sum(Payment.amount_vnd), 0)).where(
                Payment.session_id == session_id,
                Payment.status == "paid",
            )
        )
        return int(val or 0)

    def add_transaction(self, db: Session, tx: PaymentTransaction) -> PaymentTransaction:
        db.add(tx)
        db.flush()
        return tx

    def get_transaction_by_idempotency_key(
        self,
        db: Session,
        idempotency_key: str,
    ) -> PaymentTransaction | None:
        return db.scalar(
            select(PaymentTransaction).where(
                PaymentTransaction.idempotency_key == idempotency_key
            )
        )

    def list_transactions_for_payment(self, db: Session, payment_id: int) -> list[PaymentTransaction]:
        return list(
            db.scalars(
                select(PaymentTransaction)
                .where(PaymentTransaction.payment_id == payment_id)
                .order_by(PaymentTransaction.id.asc())
            )
        )

    def add_refund(self, db: Session, refund: Refund) -> Refund:
        db.add(refund)
        db.flush()
        return refund

    def get_refund_by_id(self, db: Session, refund_id: int) -> Refund | None:
        return db.get(Refund, refund_id)

    def list_refunds_for_payment(self, db: Session, payment_id: int) -> list[Refund]:
        return list(
            db.scalars(
                select(Refund)
                .where(Refund.payment_id == payment_id)
                .order_by(Refund.id.asc())
            )
        )
