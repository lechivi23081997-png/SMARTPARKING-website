"""Admin governance endpoints for accounts, vehicles, plate changes, and audit logs."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.v1.auth import _to_account_public
from app.api.v1.deps import TokenContext, require_roles
from app.api.v1.parking import to_map_response
from app.core.database import get_db
from app.schemas.auth import (
    AccountPublic,
    AdminCreateOperatorRequest,
    AdminResetPasswordRequest,
    AdminUserStatusRequest,
    MessageResponse,
)
from app.schemas.billing import (
    PaymentDetailResponse,
    PaymentResponse,
    PaymentTransactionResponse,
    RefundResponse,
    RefundReviewRequest,
    to_payment_response,
)
from app.schemas.biometric import FileDeletionQueueResponse
from app.schemas.gate import (
    CameraCreateRequest,
    CameraResponse,
    CameraUpdateRequest,
    DeviceCreateRequest,
    DeviceResponse,
    IncidentResolveRequest,
    IncidentResponse,
)
from app.schemas.parking import (
    MapCreateRequest,
    MapResponse,
    MapUpdateRequest,
    SlotCreateRequest,
    SlotResponse,
    ZoneCreateRequest,
    ZoneResponse,
)
from app.schemas.pricing import PricingConfigCreateRequest, PricingConfigResponse
from app.schemas.system import AuditLogResponse
from app.schemas.vehicle import (
    ClaimWalkInVehicleRequest,
    PlateChangeResponse,
    PlateChangeReviewRequest,
    VehicleResponse,
)
from app.services.audit_log_service import AuditLogService
from app.services.auth_service import AuthService
from app.services.device_camera_service import DeviceCameraService
from app.services.file_retention_service import FileRetentionService
from app.services.gate_camera_service import GateCameraService
from app.services.parking_slot_service import ParkingSlotService
from app.services.payment_service import PaymentService
from app.services.plate_change_service import PlateChangeService
from app.services.pricing_service import PricingService
from app.services.refund_service import RefundService
from app.services.report_export_service import AdminReportExportService
from app.services.vehicle_service import VehicleService

router = APIRouter(prefix="/admin", tags=["admin"])


class AdminRecentSessionItem(BaseModel):
    id: int
    session_code: str
    entry_plate_number: str
    slot_code: str | None = None
    zone_name: str | None = None
    ticket_type: str = "single"
    status: str
    check_in_at: datetime
    check_out_at: datetime | None = None
    duration_minutes: int = 0
    total_fee_vnd: int = 0
    entry_face_url: str | None = None
    entry_plate_url: str | None = None
    exit_face_url: str | None = None
    exit_plate_url: str | None = None


class AdminOverviewResponse(BaseModel):
    active_sessions_count: int
    total_slots: int
    available_slots: int
    occupied_slots: int
    reserved_slots: int
    blocked_slots: int
    occupancy_rate_pct: float
    today_revenue_vnd: int
    month_revenue_vnd: int
    total_paid_revenue_vnd: int
    total_payments_count: int
    total_users_count: int
    pending_plate_changes_count: int
    open_incidents_count: int
    failed_deletions_count: int
    recent_sessions: list[AdminRecentSessionItem] = Field(default_factory=list)


class AdminDetailedUserResponse(BaseModel):
    id: int
    phone: str
    email: str | None
    full_name: str
    address: str | None
    role: str
    status: str
    vehicle_id: int | None
    vehicle_plate: str | None
    vehicle_type: str | None
    face_verified: bool
    face_status: str
    last_login_at: datetime | None
    created_at: datetime


class AdminBookingItemResponse(BaseModel):
    id: int
    booking_code: str
    account_id: int
    vehicle_id: int
    plate_number: str | None
    slot_id: int
    slot_code: str | None
    reserved_start_at: datetime
    reserved_end_at: datetime
    grace_expires_at: datetime
    status: str
    cancel_reason: str | None
    created_at: datetime


class AdminSlotStatusUpdateRequest(BaseModel):
    status: Literal["available", "blocked", "maintenance"]
    reason: str = Field(default="Admin cập nhật trạng thái ô đỗ", min_length=2, max_length=255)


class SqliteBackupResponse(BaseModel):
    filename: str
    size_bytes: int
    integrity_ok: bool
    created_at: datetime


@router.get("/users", response_model=list[AccountPublic])
def admin_list_users(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[AccountPublic]:
    rows = AuthService().admin_list_users(db, limit=limit, offset=offset)
    return [_to_account_public(acc, role_code) for acc, role_code in rows]


@router.post("/operators", status_code=status.HTTP_201_CREATED, response_model=AccountPublic)
def admin_create_operator(
    body: AdminCreateOperatorRequest,
    ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> AccountPublic:
    account, role_code = AuthService().admin_create_operator(
        db,
        admin_account_id=ctx.account.id,
        phone=body.phone,
        password=body.password,
        full_name=body.full_name,
        email=body.email,
    )
    return _to_account_public(account, role_code)


@router.patch("/users/{account_id}/status", response_model=AccountPublic)
def admin_update_user_status(
    account_id: int,
    body: AdminUserStatusRequest,
    ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> AccountPublic:
    account, role_code = AuthService().admin_update_status(
        db,
        admin_account_id=ctx.account.id,
        target_account_id=account_id,
        new_status=body.status,
        reason=body.reason,
    )
    return _to_account_public(account, role_code)


@router.post("/users/{account_id}/reset-password", response_model=MessageResponse)
def admin_reset_password(
    account_id: int,
    body: AdminResetPasswordRequest,
    ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> MessageResponse:
    AuthService().admin_reset_password(
        db,
        admin_account_id=ctx.account.id,
        target_account_id=account_id,
        new_password=body.new_password,
        reason=body.reason,
    )
    return MessageResponse(message="Password reset and existing sessions revoked.")


@router.post("/vehicles/claim-walkin", response_model=VehicleResponse)
def admin_claim_walkin_vehicle(
    body: ClaimWalkInVehicleRequest,
    ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> VehicleResponse:
    vehicle = VehicleService().admin_claim_walkin_vehicle(
        db,
        admin_account_id=ctx.account.id,
        vehicle_id=body.vehicle_id,
        target_account_id=body.target_account_id,
        ownership_verified=body.ownership_verified,
        reason=body.reason,
    )
    return VehicleResponse.model_validate(vehicle)


@router.get("/plate-change-requests", response_model=list[PlateChangeResponse])
def admin_list_plate_change_requests(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    _ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[PlateChangeResponse]:
    items = PlateChangeService().admin_list_requests(db, status=status_filter, limit=limit)
    return [PlateChangeResponse.model_validate(item) for item in items]


@router.post("/plate-change-requests/{request_id}/review", response_model=PlateChangeResponse)
def admin_review_plate_change_request(
    request_id: int,
    body: PlateChangeReviewRequest,
    ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> PlateChangeResponse:
    req = PlateChangeService().admin_review_request(
        db,
        admin_account_id=ctx.account.id,
        request_id=request_id,
        decision=body.decision,
        review_note=body.review_note,
    )
    return PlateChangeResponse.model_validate(req)


@router.get("/audit-logs", response_model=list[AuditLogResponse])
def admin_list_audit_logs(
    entity_type: str | None = Query(default=None),
    action: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[AuditLogResponse]:
    logs = AuditLogService().list_logs(
        db,
        entity_type=entity_type,
        action=action,
        limit=limit,
    )
    return [AuditLogResponse.model_validate(item) for item in logs]


@router.post("/pricing", status_code=status.HTTP_201_CREATED, response_model=PricingConfigResponse)
def admin_create_pricing(
    body: PricingConfigCreateRequest,
    ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> PricingConfigResponse:
    config = PricingService().admin_create_pricing(
        db,
        admin_account_id=ctx.account.id,
        zone_id=body.zone_id,
        vehicle_type=body.vehicle_type,
        name=body.name,
        base_minutes=body.base_minutes,
        base_fee_vnd=body.base_fee_vnd,
        extra_unit_minutes=body.extra_unit_minutes,
        extra_unit_fee_vnd=body.extra_unit_fee_vnd,
        grace_period_minutes=body.grace_period_minutes,
        minimum_fee_vnd=body.minimum_fee_vnd,
        daily_max_fee_vnd=body.daily_max_fee_vnd,
        overnight_fee_vnd=body.overnight_fee_vnd,
        effective_from=body.effective_from,
        effective_to=body.effective_to,
    )
    return PricingConfigResponse.model_validate(config)


@router.post("/parking/zones", status_code=status.HTTP_201_CREATED, response_model=ZoneResponse)
def admin_create_zone(
    body: ZoneCreateRequest,
    ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> ZoneResponse:
    zone = ParkingSlotService().admin_create_zone(
        db,
        admin_account_id=ctx.account.id,
        code=body.code,
        name=body.name,
        vehicle_type=body.vehicle_type,
        floor=body.floor,
        description=body.description,
    )
    return ZoneResponse.model_validate(zone)


@router.post("/parking/slots", status_code=status.HTTP_201_CREATED, response_model=SlotResponse)
def admin_create_slot(
    body: SlotCreateRequest,
    ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> SlotResponse:
    slot = ParkingSlotService().admin_create_slot(
        db,
        admin_account_id=ctx.account.id,
        zone_id=body.zone_id,
        code=body.code,
        slot_type=body.slot_type,
    )
    return SlotResponse.model_validate(slot)


@router.get("/parking/maps", response_model=list[MapResponse])
def admin_list_maps(
    _ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[MapResponse]:
    rows = ParkingSlotService().admin_list_maps(db)
    return [to_map_response(pmap, elements) for pmap, elements in rows]


@router.post("/parking/maps", status_code=status.HTTP_201_CREATED, response_model=MapResponse)
def admin_create_map(
    body: MapCreateRequest,
    ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> MapResponse:
    pmap, elements = ParkingSlotService().admin_create_map(
        db,
        admin_account_id=ctx.account.id,
        name=body.name,
        floor=body.floor,
        width_px=body.width_px,
        height_px=body.height_px,
        background_image_path=body.background_image_path,
        is_active=body.is_active,
        elements=body.elements,
    )
    return to_map_response(pmap, elements)


@router.put("/parking/maps/{map_id}", response_model=MapResponse)
def admin_update_map(
    map_id: int,
    body: MapUpdateRequest,
    ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> MapResponse:
    pmap, elements = ParkingSlotService().admin_update_map(
        db,
        admin_account_id=ctx.account.id,
        map_id=map_id,
        name=body.name,
        width_px=body.width_px,
        height_px=body.height_px,
        background_image_path=body.background_image_path,
        is_active=body.is_active,
        elements=body.elements,
    )
    return to_map_response(pmap, elements)


@router.get("/payments", response_model=list[PaymentResponse])
def admin_list_payments(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    _ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[PaymentResponse]:
    items = PaymentService().admin_list_payments(db, status=status_filter, limit=limit)
    return [to_payment_response(item) for item in items]


@router.get("/payments/{payment_id}", response_model=PaymentDetailResponse)
def admin_get_payment_detail(
    payment_id: int,
    _ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> PaymentDetailResponse:
    payment, txs, refunds = PaymentService().admin_get_payment_detail(db, payment_id)
    return PaymentDetailResponse(
        payment=to_payment_response(payment),
        transactions=[PaymentTransactionResponse.model_validate(tx) for tx in txs],
        refunds=[RefundResponse.model_validate(rf) for rf in refunds],
    )


@router.post("/refunds/{refund_id}/review", response_model=RefundResponse)
def admin_review_refund(
    refund_id: int,
    body: RefundReviewRequest,
    ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> RefundResponse:
    refund = RefundService().admin_review_refund(
        db,
        refund_id=refund_id,
        admin_account_id=ctx.account.id,
        approve=body.approve,
        note=body.note,
    )
    return RefundResponse.model_validate(refund)


@router.get("/devices", response_model=list[DeviceResponse])
def admin_list_devices(
    _ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[DeviceResponse]:
    devices = DeviceCameraService().list_devices(db)
    return [DeviceResponse.model_validate(d) for d in devices]


@router.post("/devices", status_code=status.HTTP_201_CREATED, response_model=DeviceResponse)
def admin_create_device(
    body: DeviceCreateRequest,
    ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> DeviceResponse:
    device = DeviceCameraService().admin_create_device(
        db,
        admin_account_id=ctx.account.id,
        device_code=body.device_code,
        name=body.name,
        device_type=body.device_type,
        zone_id=body.zone_id,
        lane_direction=body.lane_direction,
        mqtt_topic=body.mqtt_topic,
        firmware_version=body.firmware_version,
    )
    return DeviceResponse.model_validate(device)


@router.get("/cameras", response_model=list[CameraResponse])
def admin_list_cameras(
    _ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[CameraResponse]:
    cameras = DeviceCameraService().list_cameras(db)
    return [CameraResponse.model_validate(c) for c in cameras]


@router.post("/cameras", status_code=status.HTTP_201_CREATED, response_model=CameraResponse)
def admin_create_camera(
    body: CameraCreateRequest,
    ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> CameraResponse:
    cam = DeviceCameraService().admin_create_camera(
        db,
        admin_account_id=ctx.account.id,
        device_id=body.device_id,
        stream_url=body.stream_url,
        resolution=body.resolution,
        fps=body.fps,
        ai_enabled=body.ai_enabled,
        confidence_threshold=body.confidence_threshold,
    )
    return CameraResponse.model_validate(cam)


@router.patch("/cameras/{camera_id}", response_model=CameraResponse)
def admin_update_camera(
    camera_id: int,
    body: CameraUpdateRequest,
    ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> CameraResponse:
    cam = DeviceCameraService().admin_update_camera(
        db,
        admin_account_id=ctx.account.id,
        camera_id=camera_id,
        stream_url=body.stream_url,
        resolution=body.resolution,
        fps=body.fps,
        ai_enabled=body.ai_enabled,
        confidence_threshold=body.confidence_threshold,
    )
    return CameraResponse.model_validate(cam)


@router.get("/deletion-queue", response_model=list[FileDeletionQueueResponse])
def admin_list_deletion_queue(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    _ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[FileDeletionQueueResponse]:
    items = FileRetentionService().list_deletion_queue(db, status=status_filter, limit=limit)
    return [FileDeletionQueueResponse.model_validate(item) for item in items]


# =========================================================
# Phase 4 — Overview KPIs, Detailed Users, Incidents, Backup & CSV/ZIP Reports
# =========================================================


@router.get("/overview", response_model=AdminOverviewResponse)
def admin_get_overview(
    _ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> AdminOverviewResponse:
    """Real-time KPIs (parked vehicles, occupancy %, today/month revenue, open incidents, recent sessions + photos)."""
    data = AdminReportExportService().get_admin_overview(db)
    return AdminOverviewResponse(**data)


@router.get("/users-detailed", response_model=list[AdminDetailedUserResponse])
def admin_list_users_detailed(
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    _ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[AdminDetailedUserResponse]:
    rows = AdminReportExportService().list_detailed_users(db, limit=limit, offset=offset)
    return [AdminDetailedUserResponse(**row) for row in rows]


@router.get("/bookings", response_model=list[AdminBookingItemResponse])
def admin_list_bookings(
    limit: int = Query(default=200, ge=1, le=1000),
    _ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[AdminBookingItemResponse]:
    rows = AdminReportExportService().list_bookings_detailed(db, limit=limit)
    return [AdminBookingItemResponse(**row) for row in rows]


@router.patch("/parking/slots/{slot_id}/status", response_model=SlotResponse)
def admin_update_slot_status(
    slot_id: int,
    body: AdminSlotStatusUpdateRequest,
    ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> SlotResponse:
    slot = ParkingSlotService().admin_update_slot_status(
        db,
        admin_account_id=ctx.account.id,
        slot_id=slot_id,
        new_status=body.status,
        reason=body.reason,
    )
    return SlotResponse.model_validate(slot)


@router.get("/incidents", response_model=list[IncidentResponse])
def admin_list_incidents(
    status_filter: str | None = Query(default=None, alias="status"),
    _ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[IncidentResponse]:
    rows = GateCameraService().list_incidents(db, status_filter=status_filter)
    return [IncidentResponse(**row) for row in rows]


@router.patch("/incidents/{incident_code}/resolve", response_model=IncidentResponse)
def admin_resolve_incident(
    incident_code: str,
    body: IncidentResolveRequest,
    ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> IncidentResponse:
    item = GateCameraService().resolve_incident(
        db,
        incident_code=incident_code,
        admin_account_id=ctx.account.id,
        resolution_note=body.resolution_note,
    )
    return IncidentResponse(**item)


@router.post("/backup", status_code=status.HTTP_201_CREATED, response_model=SqliteBackupResponse)
def admin_trigger_sqlite_backup(
    ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> SqliteBackupResponse:
    result = AdminReportExportService().create_online_sqlite_backup(
        db,
        admin_account_id=ctx.account.id,
    )
    return SqliteBackupResponse(**result)


@router.get("/backups", response_model=list[SqliteBackupResponse])
def admin_list_sqlite_backups(
    _ctx: TokenContext = Depends(require_roles("admin")),
) -> list[SqliteBackupResponse]:
    rows = AdminReportExportService().list_sqlite_backups()
    return [SqliteBackupResponse(**row) for row in rows]


@router.get("/exports/all.zip")
def admin_export_all_reports_zip(
    _ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> Response:
    """Export all 7 SQLite reports as a single downloadable UTF-8 BOM CSV ZIP bundle (Admin only)."""
    filename, zip_bytes = AdminReportExportService().export_all_zip(db)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/exports/{dataset}.csv")
def admin_export_dataset_csv(
    dataset: str,
    _ctx: TokenContext = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> Response:
    """Export one SQLite dataset as a downloadable UTF-8 BOM CSV file (Admin only)."""
    filename, csv_bytes, _count = AdminReportExportService().export_dataset_csv(db, dataset)
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
