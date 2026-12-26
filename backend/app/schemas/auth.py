"""Pydantic schemas for authentication and account management."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.biometric import FaceProfileResponse
from app.schemas.vehicle import VehicleResponse


class RegisterRequest(BaseModel):
    phone: str = Field(..., min_length=8, max_length=20)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=160)
    role: str | None = Field(default=None, max_length=32)


class CompleteRegisterRequest(BaseModel):
    """Atomic 3-step User registration: (1) Profile, (2) Single Vehicle, (3) Face Verification."""

    # Step 1: Account & Personal info
    phone: str = Field(..., min_length=8, max_length=20)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=160)
    role: str | None = Field(default=None, max_length=32)

    # Step 2: Single Vehicle
    plate_number: str = Field(..., min_length=4, max_length=24)
    vehicle_type: Literal["car", "motorbike"]
    brand: str | None = Field(default=None, max_length=60)
    model: str | None = Field(default=None, max_length=60)
    color: str | None = Field(default=None, max_length=40)

    # Step 3: Biometrics (Webcam capture or Image upload)
    face_consent_accepted: bool = True
    face_image_base64: str = Field(..., min_length=32)
    capture_source: Literal["webcam", "upload"] = "webcam"


class LoginRequest(BaseModel):
    phone: str = Field(..., min_length=8, max_length=20)
    password: str = Field(..., min_length=1, max_length=128)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


class AdminCreateOperatorRequest(BaseModel):
    phone: str = Field(..., min_length=8, max_length=20)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=160)


class AdminResetPasswordRequest(BaseModel):
    new_password: str = Field(..., min_length=8, max_length=128)
    reason: str = Field(..., min_length=3, max_length=300)


class AdminUserStatusRequest(BaseModel):
    status: Literal["active", "locked", "suspended", "deleted"]
    reason: str = Field(..., min_length=3, max_length=300)


class AccountPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    phone: str
    email: str | None
    role: str
    status: str
    last_login_at: datetime | None
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 86400
    account: AccountPublic


class CompleteRegisterResponse(TokenResponse):
    vehicle: VehicleResponse
    face_profile: FaceProfileResponse


class MessageResponse(BaseModel):
    message: str
