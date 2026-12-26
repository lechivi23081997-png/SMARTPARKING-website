"""Pydantic schemas for bookings and walk-in gate authorization."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class BookingCreateRequest(BaseModel):
    vehicle_id: int = Field(..., gt=0)
    slot_id: int = Field(..., gt=0)
    reserved_start_at: datetime
    reserved_end_at: datetime


class BookingCancelRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


class BookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    booking_code: str
    account_id: int
    vehicle_id: int
    slot_id: int
    reserved_start_at: datetime
    reserved_end_at: datetime
    grace_expires_at: datetime
    status: str
    cancelled_at: datetime | None
    cancel_reason: str | None
    created_at: datetime
    updated_at: datetime


class WalkInEntryRequest(BaseModel):
    plate_number: str = Field(..., min_length=4, max_length=20)
    vehicle_type: Literal["car", "motorbike"]
    device_id: int | None = Field(default=None, gt=0)
    zone_id: int | None = Field(default=None, gt=0)
    operator_verified: bool = False
    override_unpaid: bool = False
    override_reason: str | None = Field(default=None, max_length=300)


class WalkInDecisionResponse(BaseModel):
    allowed: bool
    vehicle_id: int
    account_id: int | None
    is_walkin_guest: bool
    booking_id: int | None = None
    allocated_slot_id: int
    allocated_slot_code: str
    pricing_config_id: int
    message: str
