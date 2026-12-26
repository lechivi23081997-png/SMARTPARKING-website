"""Public unauthenticated endpoints for Guest zone summaries and effective pricing."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.gate import PublicGateKioskResponse
from app.schemas.parking import ZoneSummaryResponse
from app.schemas.pricing import PricingConfigResponse
from app.services.gate_kiosk_state import gate_kiosk_state
from app.services.parking_slot_service import ParkingSlotService
from app.services.pricing_service import PricingService

router = APIRouter(prefix="/public", tags=["public"])


@router.get("/zones-summary", response_model=list[ZoneSummaryResponse])
def get_public_zones_summary(db: Session = Depends(get_db)) -> list[ZoneSummaryResponse]:
    rows = ParkingSlotService().get_public_zones_summary(db)
    return [ZoneSummaryResponse(**row) for row in rows]


@router.get("/pricing", response_model=list[PricingConfigResponse])
def get_public_pricing(db: Session = Depends(get_db)) -> list[PricingConfigResponse]:
    items = PricingService().list_public_pricing(db)
    return [PricingConfigResponse.model_validate(item) for item in items]


@router.get("/gate-kiosk", response_model=PublicGateKioskResponse)
def get_public_gate_kiosk(db: Session = Depends(get_db)) -> PublicGateKioskResponse:
    """Public read-only exit kiosk state (zero PII/phone exposed)."""
    data = gate_kiosk_state.reconcile_with_db(db)
    return PublicGateKioskResponse(**data)
