"""Booking endpoints (/api/v1/bookings)."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.v1.deps import TokenContext, require_roles
from app.core.database import get_db
from app.schemas.booking import (
    BookingCancelRequest,
    BookingCreateRequest,
    BookingResponse,
)
from app.services.booking_service import BookingService

router = APIRouter(prefix="/bookings", tags=["bookings"])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=BookingResponse)
def create_booking(
    body: BookingCreateRequest,
    ctx: TokenContext = Depends(require_roles("user")),
    db: Session = Depends(get_db),
) -> BookingResponse:
    booking = BookingService().create_booking(
        db,
        account_id=ctx.account.id,
        vehicle_id=body.vehicle_id,
        slot_id=body.slot_id,
        reserved_start_at=body.reserved_start_at,
        reserved_end_at=body.reserved_end_at,
    )
    return BookingResponse.model_validate(booking)


@router.get("/me", response_model=list[BookingResponse])
def list_my_bookings(
    ctx: TokenContext = Depends(require_roles("user")),
    db: Session = Depends(get_db),
) -> list[BookingResponse]:
    items = BookingService().list_my_bookings(db, ctx.account.id)
    return [BookingResponse.model_validate(item) for item in items]


@router.post("/{booking_id}/cancel", response_model=BookingResponse)
def cancel_booking(
    booking_id: int,
    body: BookingCancelRequest | None = None,
    ctx: TokenContext = Depends(require_roles("user", "admin")),
    db: Session = Depends(get_db),
) -> BookingResponse:
    booking = BookingService().cancel_booking(
        db,
        booking_id=booking_id,
        actor_account_id=ctx.account.id,
        actor_role=ctx.role,
        reason=body.reason if body else None,
    )
    return BookingResponse.model_validate(booking)
