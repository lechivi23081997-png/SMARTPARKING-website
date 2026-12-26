"""Pydantic schemas for pricing configurations."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PricingConfigCreateRequest(BaseModel):
    zone_id: int | None = Field(default=None, gt=0)
    vehicle_type: Literal["car", "motorbike"]
    name: str = Field(..., min_length=1, max_length=120)
    base_minutes: int = Field(..., ge=0)
    base_fee_vnd: int = Field(..., ge=0)
    extra_unit_minutes: int = Field(..., gt=0)
    extra_unit_fee_vnd: int = Field(..., ge=0)
    grace_period_minutes: int = Field(default=15, ge=0)
    minimum_fee_vnd: int | None = Field(default=None, ge=0)
    daily_max_fee_vnd: int | None = Field(default=None, ge=0)
    overnight_fee_vnd: int | None = Field(default=None, ge=0)
    effective_from: datetime
    effective_to: datetime | None = None


class PricingConfigResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    zone_id: int | None
    vehicle_type: str
    name: str
    base_minutes: int
    base_fee_vnd: int
    extra_unit_minutes: int
    extra_unit_fee_vnd: int
    grace_period_minutes: int
    minimum_fee_vnd: int | None
    daily_max_fee_vnd: int | None
    overnight_fee_vnd: int | None
    effective_from: datetime
    effective_to: datetime | None
    is_active: int
    created_at: datetime
