"""User vehicle and plate change request endpoints (/api/v1/vehicles)."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.v1.deps import TokenContext, require_roles
from app.core.database import get_db
from app.schemas.vehicle import (
    PlateChangeCreateRequest,
    PlateChangeResponse,
    VehicleCreateRequest,
    VehicleResponse,
)
from app.services.plate_change_service import PlateChangeService
from app.services.vehicle_service import VehicleService

router = APIRouter(prefix="/vehicles", tags=["vehicles"])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=VehicleResponse)
def register_my_vehicle(
    body: VehicleCreateRequest,
    ctx: TokenContext = Depends(require_roles("user")),
    db: Session = Depends(get_db),
) -> VehicleResponse:
    vehicle = VehicleService().register_my_vehicle(
        db,
        account_id=ctx.account.id,
        plate_number=body.plate_number,
        vehicle_type=body.vehicle_type,
        brand=body.brand,
        model=body.model,
        color=body.color,
    )
    return VehicleResponse.model_validate(vehicle)


@router.get("/me", response_model=VehicleResponse)
def get_my_vehicle(
    ctx: TokenContext = Depends(require_roles("user")),
    db: Session = Depends(get_db),
) -> VehicleResponse:
    vehicle = VehicleService().get_my_vehicle(db, ctx.account.id)
    return VehicleResponse.model_validate(vehicle)


@router.post(
    "/plate-change-requests",
    status_code=status.HTTP_201_CREATED,
    response_model=PlateChangeResponse,
)
def create_plate_change_request(
    body: PlateChangeCreateRequest,
    ctx: TokenContext = Depends(require_roles("user")),
    db: Session = Depends(get_db),
) -> PlateChangeResponse:
    req = PlateChangeService().create_request(
        db,
        account_id=ctx.account.id,
        vehicle_id=body.vehicle_id,
        new_plate_number=body.new_plate_number,
        new_vehicle_type=body.new_vehicle_type,
        reason=body.reason,
        evidence_image_path=body.evidence_image_path,
    )
    return PlateChangeResponse.model_validate(req)


@router.get("/plate-change-requests/me", response_model=list[PlateChangeResponse])
def list_my_plate_change_requests(
    ctx: TokenContext = Depends(require_roles("user")),
    db: Session = Depends(get_db),
) -> list[PlateChangeResponse]:
    items = PlateChangeService().list_my_requests(db, ctx.account.id)
    return [PlateChangeResponse.model_validate(item) for item in items]
