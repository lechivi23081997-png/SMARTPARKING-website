"""Authenticated parking slots and active floor map endpoints (/api/v1/parking)."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.deps import TokenContext, require_roles
from app.core.database import get_db
from app.models.parking import ParkingMap, ParkingMapElement
from app.schemas.parking import (
    FindCarResponse,
    MapElementResponse,
    MapResponse,
    SlotResponse,
    UpdateParkedSlotRequest,
)
from app.services.parking_slot_service import ParkingSlotService

router = APIRouter(prefix="/parking", tags=["parking"])


def to_map_response(pmap: ParkingMap, elements: list[ParkingMapElement]) -> MapResponse:
    return MapResponse(
        id=pmap.id,
        name=pmap.name,
        floor=pmap.floor,
        width_px=pmap.width_px,
        height_px=pmap.height_px,
        background_image_path=pmap.background_image_path,
        version=pmap.version,
        is_active=pmap.is_active,
        created_at=pmap.created_at,
        updated_at=pmap.updated_at,
        elements=[MapElementResponse.model_validate(el) for el in elements],
    )


@router.get("/slots", response_model=list[SlotResponse])
def list_parking_slots(
    zone_id: int | None = Query(default=None, gt=0),
    status: str | None = Query(default=None),
    _ctx: TokenContext = Depends(require_roles("user", "operator", "admin")),
    db: Session = Depends(get_db),
) -> list[SlotResponse]:
    slots = ParkingSlotService().list_slots(db, zone_id=zone_id, status=status)
    return [SlotResponse.model_validate(slot) for slot in slots]


@router.get("/maps/active", response_model=list[MapResponse])
def get_active_parking_maps(
    floor: str | None = Query(default=None),
    _ctx: TokenContext = Depends(require_roles("user", "operator", "admin")),
    db: Session = Depends(get_db),
) -> list[MapResponse]:
    rows = ParkingSlotService().get_active_maps(db, floor=floor)
    return [to_map_response(pmap, elements) for pmap, elements in rows]


@router.get("/find-car", response_model=FindCarResponse)
def find_parked_car(
    plate: str | None = Query(default=None, max_length=30),
    ctx: TokenContext = Depends(require_roles("user", "operator", "admin")),
    db: Session = Depends(get_db),
) -> FindCarResponse:
    """Locate an active parked car by license plate (defaults to current User's vehicle)."""
    result = ParkingSlotService().find_car_by_plate(
        db,
        plate_number=plate,
        actor_account_id=ctx.account.id,
        actor_role=ctx.role,
    )
    return FindCarResponse(**result)


@router.put("/my-location", response_model=FindCarResponse)
def update_my_parked_location(
    body: UpdateParkedSlotRequest,
    ctx: TokenContext = Depends(require_roles("user")),
    db: Session = Depends(get_db),
) -> FindCarResponse:
    """Save or update the current parked slot for the User's active session."""
    result = ParkingSlotService().update_my_parked_slot(
        db,
        account_id=ctx.account.id,
        slot_id=body.slot_id,
    )
    return FindCarResponse(**result)
