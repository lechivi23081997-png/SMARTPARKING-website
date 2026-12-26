"""Parking session endpoints (/api/v1/sessions)."""

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import TokenContext, require_roles
from app.core.database import get_db
from app.models.parking import ParkingSlot, ParkingZone
from app.repositories.operations_repo import SessionRepository
from app.schemas.billing import (
    PaymentCreateRequest,
    PaymentResponse,
    SessionQuoteResponse,
    SessionResponse,
    to_payment_response,
    to_session_response,
)
from app.services.parking_session_service import ParkingSessionService
from app.services.payment_service import PaymentService

router = APIRouter(prefix="/sessions", tags=["sessions"])


def enrich_sessions(db: Session, items: list) -> list[SessionResponse]:
    """Attach slot code, zone info, duration, and ticket type without N+1 queries."""
    if not items:
        return []
    slot_ids = {item.slot_id for item in items}
    slots = {
        s.id: s
        for s in db.scalars(select(ParkingSlot).where(ParkingSlot.id.in_(slot_ids))).all()
    }
    zone_ids = {s.zone_id for s in slots.values()}
    zones = {
        z.id: z
        for z in db.scalars(select(ParkingZone).where(ParkingZone.id.in_(zone_ids))).all()
    }
    results: list[SessionResponse] = []
    for item in items:
        slot = slots.get(item.slot_id)
        zone = zones.get(slot.zone_id) if slot is not None else None
        results.append(to_session_response(item, slot=slot, zone=zone))
    return results


@router.get("/me", response_model=list[SessionResponse])
def list_my_sessions(
    ctx: TokenContext = Depends(require_roles("user")),
    db: Session = Depends(get_db),
) -> list[SessionResponse]:
    items = ParkingSessionService().list_my_sessions(db, ctx.account.id)
    return enrich_sessions(db, items)


@router.get("/{session_id}/quote", response_model=SessionQuoteResponse)
def get_session_quote(
    session_id: int,
    ctx: TokenContext = Depends(require_roles("user", "operator", "admin")),
    db: Session = Depends(get_db),
) -> SessionQuoteResponse:
    quote = ParkingSessionService().quote_and_refresh_estimated_fee(
        db,
        session_id=session_id,
        actor_account_id=ctx.account.id,
        actor_role=ctx.role,
    )
    return SessionQuoteResponse(**quote)


@router.post(
    "/{session_id}/payments",
    status_code=status.HTTP_201_CREATED,
    response_model=PaymentResponse,
)
def create_session_payment(
    session_id: int,
    body: PaymentCreateRequest,
    ctx: TokenContext = Depends(require_roles("user", "admin")),
    db: Session = Depends(get_db),
) -> PaymentResponse:
    payment = PaymentService().create_payment(
        db,
        session_id=session_id,
        method=body.method,
        actor_account_id=ctx.account.id,
        actor_role=ctx.role,
    )
    session = SessionRepository().get_by_id(db, payment.session_id)
    return to_payment_response(payment, session=session)
