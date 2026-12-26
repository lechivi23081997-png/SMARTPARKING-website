"""Pydantic schemas for devices, cameras, gate_events, and MQTT outbox."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.billing import PaymentResponse


class DeviceCreateRequest(BaseModel):
    device_code: str = Field(..., min_length=1, max_length=60)
    name: str = Field(..., min_length=1, max_length=120)
    device_type: str = Field(..., min_length=2, max_length=40)
    zone_id: int | None = Field(default=None, gt=0)
    lane_direction: Literal["in", "out", "both", "none"] = "none"
    mqtt_topic: str | None = Field(default=None, max_length=160)
    firmware_version: str | None = Field(default=None, max_length=60)


class DeviceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device_code: str
    name: str
    device_type: str
    zone_id: int | None
    lane_direction: str
    mqtt_topic: str | None
    status: str
    last_heartbeat_at: datetime | None
    firmware_version: str | None
    created_at: datetime
    updated_at: datetime


class HeartbeatRequest(BaseModel):
    status: Literal["online", "offline", "maintenance", "error"] = "online"
    firmware_version: str | None = Field(default=None, max_length=60)


class CameraCreateRequest(BaseModel):
    device_id: int = Field(..., gt=0)
    stream_url: str = Field(..., min_length=1, max_length=255)
    resolution: str = Field(..., min_length=3, max_length=40)
    fps: int = Field(..., gt=0)
    ai_enabled: Literal[0, 1] = 1
    confidence_threshold: float = Field(default=0.85, ge=0.0, le=1.0)


class CameraUpdateRequest(BaseModel):
    stream_url: str | None = Field(default=None, min_length=1, max_length=255)
    resolution: str | None = Field(default=None, min_length=3, max_length=40)
    fps: int | None = Field(default=None, gt=0)
    ai_enabled: Literal[0, 1] | None = None
    confidence_threshold: float | None = Field(default=None, ge=0.0, le=1.0)


class CameraResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device_id: int
    stream_url: str
    resolution: str
    fps: int
    ai_enabled: int
    confidence_threshold: float
    created_at: datetime
    updated_at: datetime


class GateEventIngestRequest(BaseModel):
    device_id: int = Field(..., gt=0)
    device_event_id: str = Field(..., min_length=1, max_length=120)
    lane_direction: Literal["in", "out"]
    event_type: Literal[
        "plate_detected",
        "face_detected",
        "entry_requested",
        "exit_requested",
        "barrier_open_commanded",
        "vehicle_passed_confirmed",
        "barrier_closed",
        "sensor_timeout",
        "access_denied",
        "manual_override",
    ]
    sensor_confirmed: Literal[0, 1] = 0
    detected_plate: str | None = Field(default=None, max_length=30)
    ai_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    snapshot_image_path: str | None = Field(default=None, max_length=255)
    session_id: int | None = Field(default=None, gt=0)
    vehicle_id: int | None = Field(default=None, gt=0)
    slot_id: int | None = Field(default=None, gt=0)
    booking_id: int | None = Field(default=None, gt=0)
    payload_json: str | None = None
    occurred_at: datetime | None = None


class GateEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device_id: int
    device_event_id: str
    session_id: int | None
    operator_account_id: int | None
    lane_direction: str
    event_type: str
    detected_plate: str | None
    ai_confidence: float | None
    snapshot_image_path: str | None
    sensor_confirmed: int
    payload_json: str | None = None
    occurred_at: datetime
    created_at: datetime


class ManualOverrideRequest(BaseModel):
    device_id: int = Field(..., gt=0)
    lane_direction: Literal["in", "out"]
    action: Literal["open", "close"] = "open"
    reason: str = Field(..., min_length=3, max_length=300)
    session_id: int | None = Field(default=None, gt=0)


class MqttAckRequest(BaseModel):
    command_id: str = Field(..., min_length=1, max_length=80)


class MqttOutboxResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    command_id: str
    device_id: int
    gate_event_id: int | None
    topic: str
    payload_json: str
    status: str
    retry_count: int
    max_retries: int
    next_retry_at: datetime | None
    ack_received_at: datetime | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime


class GateEntryVerifyRequest(BaseModel):
    """Way A 2-camera Entry verification (Cam 1 Entry Face + Cam 2 Entry Plate)."""

    plate_number: str = Field(..., min_length=4, max_length=24)
    vehicle_type: Literal["car", "motorbike"] = "car"
    entry_face_image_base64: str | None = None
    entry_plate_image_base64: str | None = None
    source_mode: Literal["webcam", "upload", "simulator"] = "webcam"
    auto_open_barrier: bool = True
    override_unpaid: bool = False
    override_reason: str | None = Field(default=None, max_length=300)


class GateEntryVerifyResponse(BaseModel):
    allowed: bool
    session_id: int
    session_code: str
    plate_number: str
    vehicle_type: str
    slot_id: int
    slot_code: str
    zone_name: str | None = None
    floor: str | None = None
    check_in_at: datetime
    ticket_type: str
    is_walkin_guest: bool
    face_match_status: str
    face_confidence: float
    plate_confidence: float
    entry_face_url: str | None = None
    entry_plate_url: str | None = None
    barrier_command_enqueued: bool = False
    barrier_command_id: str | None = None
    message: str


class GateExitVerifyRequest(BaseModel):
    """Way A 2-camera Exit parallel verification (Cam 3 Exit Face + Cam 4 Exit Plate)."""

    plate_number: str | None = Field(default=None, max_length=24)
    session_id: int | None = Field(default=None, gt=0)
    exit_face_image_base64: str | None = None
    exit_plate_image_base64: str | None = None
    source_mode: Literal["webcam", "upload", "simulator"] = "webcam"
    confirm_exit_now: bool = False


class GateExitVerifyResponse(BaseModel):
    session_id: int
    session_code: str
    session_status: str
    entry_plate_number: str
    exit_plate_number: str
    plate_matched: bool
    face_matched: bool
    face_similarity: float
    slot_code: str | None = None
    ticket_type: str
    check_in_at: datetime
    check_out_at: datetime | None = None
    duration_minutes: int
    total_fee_vnd: int
    paid_sum_vnd: int
    remaining_vnd: int
    payment_required: bool
    auto_barrier_opened: bool
    barrier_command_id: str | None = None
    entry_face_url: str | None = None
    entry_plate_url: str | None = None
    exit_face_url: str | None = None
    exit_plate_url: str | None = None
    payment_id: int | None = None
    payment_code: str | None = None
    transfer_description: str | None = None
    qr_image_url: str | None = None
    qr_payload: str | None = None
    bank_code: str | None = None
    bank_account_number: str | None = None
    bank_account_name: str | None = None
    message: str


class GatePlateCorrectRequest(BaseModel):
    lane_direction: Literal["in", "out"]
    session_id: int | None = Field(default=None, gt=0)
    old_plate_number: str = Field(..., min_length=2, max_length=24)
    corrected_plate_number: str = Field(..., min_length=4, max_length=24)
    reason: str = Field(..., min_length=3, max_length=300)


class GatePlateCorrectResponse(BaseModel):
    lane_direction: str
    old_plate_number: str
    corrected_plate_number: str
    session_id: int | None = None
    matched_open_session_id: int | None = None
    matched_vehicle_id: int | None = None
    message: str


class IncidentCreateRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=120)
    description: str = Field(..., min_length=5, max_length=500)
    lane_direction: Literal["in", "out", "general"] = "general"
    severity: Literal["low", "medium", "high"] = "medium"
    plate_number: str | None = Field(default=None, max_length=24)
    session_id: int | None = Field(default=None, gt=0)


class IncidentResolveRequest(BaseModel):
    resolution_note: str = Field(..., min_length=3, max_length=300)


class IncidentResponse(BaseModel):
    incident_code: str
    title: str
    description: str
    lane_direction: str
    severity: str
    plate_number: str | None = None
    session_id: int | None = None
    status: str
    reported_by_account_id: int | None = None
    reported_by_role: str
    reported_at: datetime
    resolved_by_account_id: int | None = None
    resolution_note: str | None = None
    resolved_at: datetime | None = None


class GateExitEvaluateRequest(BaseModel):
    plate_number: str = Field(..., min_length=4, max_length=32)
    face_verified: bool = True
    face_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    override_face: bool = False
    override_reason: str | None = Field(default=None, max_length=255)
    exit_face_image_base64: str | None = None
    exit_plate_image_base64: str | None = None


class GateExitEvaluateResponse(BaseModel):
    decision: Literal["ALLOW_EXIT_PREPAID", "REQUIRE_PAYMENT", "DENY_FACE_MISMATCH"]
    session_id: int
    session_code: str
    plate_number: str
    slot_code: str | None = None
    ticket_type: str
    check_in_at: datetime
    check_out_preview_at: datetime
    duration_minutes: int
    total_fee_vnd: int
    paid_sum_vnd: int
    remaining_vnd: int
    prepaid_within_15m: bool
    face_verified: bool
    face_confidence: float | None = None
    barrier_opened: bool
    barrier_command_id: str | None = None
    payment: PaymentResponse | None = None
    entry_face_url: str | None = None
    entry_plate_url: str | None = None
    exit_face_url: str | None = None
    exit_plate_url: str | None = None
    kiosk_status: str
    message: str


class PublicGateKioskResponse(BaseModel):
    status: Literal["idle", "waiting_payment", "paid_open", "face_warning"]
    plate_number: str | None = None
    check_in_at: datetime | None = None
    check_out_at: datetime | None = None
    amount_vnd: int = 0
    payment_id: int | None = None
    payment_code: str | None = None
    transfer_content: str | None = None
    qr_image_url: str | None = None
    qr_payload: str | None = None
    bank_code: str | None = None
    bank_account_number: str | None = None
    bank_account_name: str | None = None
    total_slots: int = 0
    available_slots: int = 0
    message: str
    updated_at: datetime | None = None


class MonitorSnapshotResponse(BaseModel):
    zones: list[dict[str, object]]
    slots: list[dict[str, object]]
    open_sessions: list[dict[str, object]]
    recent_events: list[dict[str, object]]
    kiosk: PublicGateKioskResponse
    latest_entry: dict[str, object] | None = None
    latest_exit: dict[str, object] | None = None
    face_alert: dict[str, object] | None = None
    server_time: datetime
