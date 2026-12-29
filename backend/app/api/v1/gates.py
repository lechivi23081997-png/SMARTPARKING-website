"""Gate operation endpoints (/api/v1/gates)."""

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.v1.deps import TokenContext, _bearer_scheme, get_current_token_context, require_roles
from app.api.v1.sessions import enrich_sessions
from app.core.database import get_db
from app.core.exceptions import BadRequestError, ForbiddenError, NotFoundError, UnauthorizedError
from app.core.security import verify_snapshot_signature
from app.core.storage import DEFAULT_STORAGE_ROOT, resolve_storage_path
from app.schemas.billing import SessionResponse
from app.schemas.booking import WalkInDecisionResponse, WalkInEntryRequest
from app.schemas.gate import (
    DeviceResponse,
    GateEntryVerifyRequest,
    GateEntryVerifyResponse,
    GateEventIngestRequest,
    GateEventResponse,
    GateExitEvaluateRequest,
    GateExitEvaluateResponse,
    GateExitVerifyRequest,
    GateExitVerifyResponse,
    GatePlateCorrectRequest,
    GatePlateCorrectResponse,
    HeartbeatRequest,
    IncidentCreateRequest,
    IncidentResponse,
    ManualOverrideRequest,
    MonitorSnapshotResponse,
    MqttAckRequest,
    MqttOutboxResponse,
)
from app.services.device_camera_service import DeviceCameraService
from app.services.gate_camera_service import GateCameraService
from app.services.gate_event_service import GateEventService
from app.services.parking_session_service import ParkingSessionService
from app.services.walkin_service import WalkInService
from app.workers.mqtt_outbox_worker import MqttOutboxWorker

router = APIRouter(prefix="/gates", tags=["gates"])


class ExitedUnpaidOverrideRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=300)


@router.post("/walk-in/entry", response_model=WalkInDecisionResponse)
def evaluate_walkin_entry(
    body: WalkInEntryRequest,
    ctx: TokenContext = Depends(require_roles("operator", "admin")),
    db: Session = Depends(get_db),
) -> WalkInDecisionResponse:
    result = WalkInService().evaluate_walkin_entry(
        db,
        operator_account_id=ctx.account.id,
        operator_role=ctx.role,
        plate_number=body.plate_number,
        vehicle_type=body.vehicle_type,
        device_id=body.device_id,
        zone_id=body.zone_id,
        operator_verified=body.operator_verified,
        override_unpaid=body.override_unpaid,
        override_reason=body.override_reason,
    )
    return WalkInDecisionResponse(**result)


@router.post("/events", response_model=GateEventResponse)
def ingest_gate_event(
    body: GateEventIngestRequest,
    ctx: TokenContext = Depends(require_roles("operator", "admin")),
    db: Session = Depends(get_db),
) -> GateEventResponse:
    event, _replayed = GateEventService().ingest_event(
        db,
        actor_account_id=ctx.account.id,
        device_id=body.device_id,
        device_event_id=body.device_event_id,
        lane_direction=body.lane_direction,
        event_type=body.event_type,
        sensor_confirmed=body.sensor_confirmed,
        detected_plate=body.detected_plate,
        ai_confidence=body.ai_confidence,
        snapshot_image_path=body.snapshot_image_path,
        session_id=body.session_id,
        vehicle_id=body.vehicle_id,
        slot_id=body.slot_id,
        booking_id=body.booking_id,
        payload_json=body.payload_json,
        occurred_at=body.occurred_at,
    )
    return GateEventResponse.model_validate(event)


@router.get("/events", response_model=list[GateEventResponse])
def list_gate_events(
    device_id: int | None = Query(default=None, gt=0),
    session_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=100, ge=1, le=500),
    _ctx: TokenContext = Depends(require_roles("operator", "admin")),
    db: Session = Depends(get_db),
) -> list[GateEventResponse]:
    events = GateEventService().list_events(
        db,
        device_id=device_id,
        session_id=session_id,
        limit=limit,
    )
    return [GateEventResponse.model_validate(item) for item in events]


@router.post("/manual-override", response_model=GateEventResponse)
def gate_manual_override(
    body: ManualOverrideRequest,
    ctx: TokenContext = Depends(require_roles("operator", "admin")),
    db: Session = Depends(get_db),
) -> GateEventResponse:
    event = GateEventService().manual_override(
        db,
        operator_account_id=ctx.account.id,
        operator_role=ctx.role,
        device_id=body.device_id,
        lane_direction=body.lane_direction,
        action=body.action,
        reason=body.reason,
        session_id=body.session_id,
    )
    return GateEventResponse.model_validate(event)


@router.get("/snapshots/{filename}")
def get_gate_snapshot_image(
    filename: str,
    exp: int | None = Query(default=None),
    sig: str | None = Query(default=None),
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> FileResponse:
    """Serve stored gate verification snapshots via short-lived HMAC signed URL or Operator/Admin JWT."""
    clean = filename.strip()
    if not clean or "/" in clean or "\\" in clean or ".." in clean:
        raise BadRequestError("Invalid snapshot filename.", code="INVALID_STORAGE_PATH")

    authorized = False
    if exp is not None and sig is not None and verify_snapshot_signature(clean, exp, sig):
        authorized = True
    elif credentials is not None:
        ctx = get_current_token_context(credentials=credentials, db=db)
        if ctx.role not in ("operator", "admin"):
            raise ForbiddenError("Insufficient permissions to view gate snapshots.", code="FORBIDDEN")
        authorized = True

    if not authorized:
        raise UnauthorizedError(
            "Snapshot requires a valid signed URL or Operator/Admin Bearer token.",
            code="SNAPSHOT_AUTH_REQUIRED",
        )

    file_path = resolve_storage_path(f"gates/{clean}", DEFAULT_STORAGE_ROOT)
    if not file_path.exists() or not file_path.is_file():
        raise NotFoundError("Snapshot image not found.", code="SNAPSHOT_NOT_FOUND")
    return FileResponse(file_path)


@router.post(
    "/verify-entry",
    status_code=status.HTTP_201_CREATED,
    response_model=GateEntryVerifyResponse,
)
def verify_gate_entry_2cam(
    body: GateEntryVerifyRequest,
    ctx: TokenContext = Depends(require_roles("operator", "admin")),
    db: Session = Depends(get_db),
) -> GateEntryVerifyResponse:
    """Process Cam 1 (Entry Face) + Cam 2 (Entry Plate) and open session + entry barrier."""
    res = GateCameraService().verify_entry_2cam(
        db,
        operator_account_id=ctx.account.id,
        operator_role=ctx.role,
        plate_number=body.plate_number,
        vehicle_type=body.vehicle_type,
        entry_face_image_base64=body.entry_face_image_base64,
        entry_plate_image_base64=body.entry_plate_image_base64,
        source_mode=body.source_mode,
        auto_open_barrier=body.auto_open_barrier,
        override_unpaid=body.override_unpaid,
        override_reason=body.override_reason,
    )
    return GateEntryVerifyResponse(**res)


@router.post("/verify-exit", response_model=GateExitVerifyResponse)
def verify_gate_exit_2cam(
    body: GateExitVerifyRequest,
    ctx: TokenContext = Depends(require_roles("operator", "admin")),
    db: Session = Depends(get_db),
) -> GateExitVerifyResponse:
    """Process Cam 3 (Exit Face) + Cam 4 (Exit Plate) side-by-side against entry media."""
    res = GateCameraService().verify_exit_2cam(
        db,
        operator_account_id=ctx.account.id,
        operator_role=ctx.role,
        plate_number=body.plate_number,
        session_id=body.session_id,
        exit_face_image_base64=body.exit_face_image_base64,
        exit_plate_image_base64=body.exit_plate_image_base64,
        source_mode=body.source_mode,
        confirm_exit_now=body.confirm_exit_now,
    )
    return GateExitVerifyResponse(**res)


@router.post("/correct-plate", response_model=GatePlateCorrectResponse)
def correct_gate_plate(
    body: GatePlateCorrectRequest,
    ctx: TokenContext = Depends(require_roles("operator", "admin")),
    db: Session = Depends(get_db),
) -> GatePlateCorrectResponse:
    """Allow Operator to correct an AI-misread plate at entry or exit with full audit log."""
    res = GateCameraService().correct_plate_at_gate(
        db,
        operator_account_id=ctx.account.id,
        operator_role=ctx.role,
        lane_direction=body.lane_direction,
        old_plate_number=body.old_plate_number,
        corrected_plate_number=body.corrected_plate_number,
        reason=body.reason,
        session_id=body.session_id,
    )
    return GatePlateCorrectResponse(**res)


@router.post(
    "/incidents",
    status_code=status.HTTP_201_CREATED,
    response_model=IncidentResponse,
)
def report_gate_incident(
    body: IncidentCreateRequest,
    ctx: TokenContext = Depends(require_roles("operator", "admin")),
    db: Session = Depends(get_db),
) -> IncidentResponse:
    """Submit a gate incident report / call manager alert saved for Admin resolution."""
    res = GateCameraService().report_incident(
        db,
        actor_account_id=ctx.account.id,
        actor_role=ctx.role,
        title=body.title,
        description=body.description,
        lane_direction=body.lane_direction,
        severity=body.severity,
        plate_number=body.plate_number,
        session_id=body.session_id,
    )
    return IncidentResponse(**res)


@router.get("/incidents", response_model=list[IncidentResponse])
def list_gate_incidents(
    status_filter: str | None = Query(default=None, alias="status"),
    _ctx: TokenContext = Depends(require_roles("operator", "admin")),
    db: Session = Depends(get_db),
) -> list[IncidentResponse]:
    items = GateCameraService().list_incidents(db, status_filter=status_filter)
    return [IncidentResponse(**item) for item in items]


@router.post("/mqtt/ack", response_model=MqttOutboxResponse)
def mqtt_command_ack(
    body: MqttAckRequest,
    _ctx: TokenContext = Depends(require_roles("operator", "admin")),
    db: Session = Depends(get_db),
) -> MqttOutboxResponse:
    cmd = MqttOutboxWorker().handle_ack(db, command_id=body.command_id)
    return MqttOutboxResponse.model_validate(cmd)


@router.post("/devices/{device_id}/heartbeat", response_model=DeviceResponse)
def device_heartbeat(
    device_id: int,
    body: HeartbeatRequest,
    _ctx: TokenContext = Depends(require_roles("operator", "admin")),
    db: Session = Depends(get_db),
) -> DeviceResponse:
    device = DeviceCameraService().record_heartbeat(
        db,
        device_id=device_id,
        status=body.status,
        firmware_version=body.firmware_version,
    )
    return DeviceResponse.model_validate(device)


@router.get("/devices", response_model=list[DeviceResponse])
def list_gate_devices(
    _ctx: TokenContext = Depends(require_roles("operator", "admin")),
    db: Session = Depends(get_db),
) -> list[DeviceResponse]:
    """Read-only list of gate devices so Operator console can auto-bind entry/exit lanes."""
    devices = DeviceCameraService().list_devices(db)
    return [DeviceResponse.model_validate(d) for d in devices]


@router.get("/sessions", response_model=list[SessionResponse])
def list_gate_sessions(
    status_filter: str = Query(default="open", alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    _ctx: TokenContext = Depends(require_roles("operator", "admin")),
    db: Session = Depends(get_db),
) -> list[SessionResponse]:
    """Read-only list of parking sessions for Operator exit-lane lookup and monitoring."""
    items = ParkingSessionService().list_sessions_for_operator(
        db,
        status_filter=status_filter,
        limit=limit,
    )
    return enrich_sessions(db, items)


@router.post("/sessions/{session_id}/exited-unpaid-override", response_model=SessionResponse)
def exited_unpaid_override(
    session_id: int,
    body: ExitedUnpaidOverrideRequest,
    ctx: TokenContext = Depends(require_roles("operator", "admin")),
    db: Session = Depends(get_db),
) -> SessionResponse:
    session = ParkingSessionService().operator_override_exited_unpaid(
        db,
        session_id=session_id,
        actor_account_id=ctx.account.id,
        actor_role=ctx.role,
        reason=body.reason,
    )
    return SessionResponse.model_validate(session)


@router.post("/exit/evaluate", response_model=GateExitEvaluateResponse)
def evaluate_exit_gate(
    body: GateExitEvaluateRequest,
    ctx: TokenContext = Depends(require_roles("operator", "admin")),
    db: Session = Depends(get_db),
) -> GateExitEvaluateResponse:
    """Smart exit evaluation: face check + 15-min prepaid check + auto-open barrier or issue VietQR."""
    res = GateCameraService().evaluate_exit_gate(
        db,
        operator_account_id=ctx.account.id,
        operator_role=ctx.role,
        plate_number=body.plate_number,
        face_verified=body.face_verified,
        face_confidence=body.face_confidence,
        override_face=body.override_face,
        override_reason=body.override_reason,
        exit_face_image_base64=body.exit_face_image_base64,
        exit_plate_image_base64=body.exit_plate_image_base64,
    )
    return GateExitEvaluateResponse(**res)


@router.get("/monitor-snapshot", response_model=MonitorSnapshotResponse)
def get_monitor_snapshot(
    _ctx: TokenContext = Depends(require_roles("operator", "admin")),
    db: Session = Depends(get_db),
) -> MonitorSnapshotResponse:
    """Single lightweight 5-second snapshot for the locked 100vh Gate Monitor screen."""
    res = GateCameraService().build_monitor_snapshot(db)
    return MonitorSnapshotResponse(**res)
