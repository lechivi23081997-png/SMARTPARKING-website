"""Pydantic schemas for parking zones, slots, capacity summaries, and 2D maps."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ZoneCreateRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=20)
    name: str = Field(..., min_length=1, max_length=120)
    vehicle_type: Literal["car", "motorbike"]
    floor: str = Field(..., min_length=1, max_length=20)
    description: str | None = Field(default=None, max_length=300)


class ZoneResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    vehicle_type: str
    floor: str
    description: str | None
    is_active: int
    created_at: datetime


class ZoneSummaryResponse(BaseModel):
    """Public zone-level capacity summary (no individual slot IDs or plates exposed)."""

    zone_id: int
    code: str
    name: str
    vehicle_type: str
    floor: str
    total_slots: int
    available_slots: int
    occupied_slots: int
    reserved_slots: int
    blocked_slots: int


class SlotCreateRequest(BaseModel):
    zone_id: int = Field(..., gt=0)
    code: str = Field(..., min_length=1, max_length=30)
    slot_type: Literal["standard", "ev", "disabled", "vip"] = "standard"


class SlotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    zone_id: int
    code: str
    slot_type: str
    status: str
    is_active: int
    created_at: datetime


MapElementTypeLiteral = Literal[
    "slot",
    "lane",
    "gate_in",
    "gate_out",
    "wall",
    "pillar",
    "label",
]


class MapElementInput(BaseModel):
    element_type: MapElementTypeLiteral
    slot_id: int | None = Field(default=None, gt=0)
    label: str | None = Field(default=None, max_length=80)
    x: float
    y: float
    width: float = Field(..., gt=0)
    height: float = Field(..., gt=0)
    rotation_deg: float = 0.0
    metadata_json: str | None = None


class MapElementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    map_id: int
    slot_id: int | None
    element_type: str
    label: str | None
    x: float
    y: float
    width: float
    height: float
    rotation_deg: float
    metadata_json: str | None


class MapCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    floor: str = Field(..., min_length=1, max_length=20)
    width_px: int = Field(..., gt=0)
    height_px: int = Field(..., gt=0)
    background_image_path: str | None = Field(default=None, max_length=255)
    is_active: Literal[0, 1] = 1
    elements: list[MapElementInput] = Field(default_factory=list)


class MapUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    width_px: int | None = Field(default=None, gt=0)
    height_px: int | None = Field(default=None, gt=0)
    background_image_path: str | None = Field(default=None, max_length=255)
    is_active: Literal[0, 1] | None = None
    elements: list[MapElementInput] | None = None


class MapResponse(BaseModel):
    id: int
    name: str
    floor: str
    width_px: int
    height_px: int
    background_image_path: str | None
    version: int
    is_active: int
    created_at: datetime
    updated_at: datetime
    elements: list[MapElementResponse]


class UpdateParkedSlotRequest(BaseModel):
    slot_id: int = Field(..., gt=0)


class FindCarResponse(BaseModel):
    found: bool
    plate_number: str
    session_id: int | None = None
    session_code: str | None = None
    session_status: str | None = None
    check_in_at: datetime | None = None
    estimated_fee_vnd: int | None = None
    slot_id: int | None = None
    slot_code: str | None = None
    zone_id: int | None = None
    zone_code: str | None = None
    zone_name: str | None = None
    floor: str | None = None
    vehicle_type: str | None = None
    message: str
