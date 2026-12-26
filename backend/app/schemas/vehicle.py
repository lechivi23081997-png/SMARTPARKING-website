"""Pydantic schemas for vehicles and plate change requests."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class VehicleCreateRequest(BaseModel):
    plate_number: str = Field(..., min_length=4, max_length=20)
    vehicle_type: Literal["car", "motorbike"]
    brand: str | None = Field(default=None, max_length=80)
    model: str | None = Field(default=None, max_length=80)
    color: str | None = Field(default=None, max_length=40)


class VehicleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    account_id: int | None
    plate_number: str
    vehicle_type: str
    brand: str | None
    model: str | None
    color: str | None
    is_active: int
    created_at: datetime
    updated_at: datetime


class ClaimWalkInVehicleRequest(BaseModel):
    vehicle_id: int = Field(..., gt=0)
    target_account_id: int = Field(..., gt=0)
    ownership_verified: bool
    reason: str = Field(..., min_length=3, max_length=300)


class PlateChangeCreateRequest(BaseModel):
    vehicle_id: int = Field(..., gt=0)
    new_plate_number: str = Field(..., min_length=4, max_length=20)
    new_vehicle_type: Literal["car", "motorbike"]
    reason: str = Field(..., min_length=3, max_length=300)
    evidence_image_path: str | None = Field(default=None, max_length=255)


class PlateChangeReviewRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    review_note: str | None = Field(default=None, max_length=300)


class PlateChangeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    vehicle_id: int
    requested_by_account_id: int
    old_plate_number: str
    old_vehicle_type: str
    new_plate_number: str
    new_vehicle_type: str
    reason: str
    evidence_image_path: str | None
    status: str
    reviewed_by_account_id: int | None
    review_note: str | None
    reviewed_at: datetime | None
    created_at: datetime
