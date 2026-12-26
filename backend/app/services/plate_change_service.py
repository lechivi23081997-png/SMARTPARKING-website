"""Vehicle Plate Change Request service (User request + Admin review)."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import begin_immediate
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, map_integrity_error
from app.core.storage import normalize_relative_path
from app.core.types import utc_now
from app.models.vehicles import VehiclePlateChangeRequest
from app.repositories.vehicle_repo import PlateChangeRepository, VehicleRepository
from app.services.audit_log_service import AuditLogService
from app.services.notification_service import NotificationService
from app.services.vehicle_service import normalize_plate


class PlateChangeService:
    """Manages user requests to change plate_number/vehicle_type and Admin approval."""

    def __init__(
        self,
        vehicle_repo: VehicleRepository | None = None,
        plate_repo: PlateChangeRepository | None = None,
        audit: AuditLogService | None = None,
        notifications: NotificationService | None = None,
    ) -> None:
        self.vehicle_repo = vehicle_repo or VehicleRepository()
        self.plate_repo = plate_repo or PlateChangeRepository()
        self.audit = audit or AuditLogService()
        self.notifications = notifications or NotificationService()

    def create_request(
        self,
        db: Session,
        *,
        account_id: int,
        vehicle_id: int,
        new_plate_number: str,
        new_vehicle_type: str,
        reason: str,
        evidence_image_path: str | None = None,
    ) -> VehiclePlateChangeRequest:
        clean_new_plate = normalize_plate(new_plate_number)
        clean_evidence = (
            normalize_relative_path(evidence_image_path)
            if evidence_image_path and evidence_image_path.strip()
            else None
        )
        try:
            with begin_immediate(db):
                vehicle = self.vehicle_repo.get_by_id(db, vehicle_id)
                if vehicle is None or vehicle.is_active != 1:
                    raise NotFoundError("Active vehicle not found.", code="VEHICLE_NOT_FOUND")
                if vehicle.account_id != account_id:
                    raise ForbiddenError("Cannot request plate change for another user's vehicle.")

                req = VehiclePlateChangeRequest(
                    vehicle_id=vehicle.id,
                    requested_by_account_id=account_id,
                    old_plate_number=vehicle.plate_number,
                    old_vehicle_type=vehicle.vehicle_type,
                    new_plate_number=clean_new_plate,
                    new_vehicle_type=new_vehicle_type,
                    reason=reason.strip(),
                    evidence_image_path=clean_evidence,
                    status="pending",
                )
                self.plate_repo.add(db, req)
                self.audit.record(
                    db,
                    actor_account_id=account_id,
                    actor_role="user",
                    action="PLATE_CHANGE_REQUESTED",
                    entity_type="vehicle_plate_change_request",
                    entity_id=req.id,
                    after={
                        "vehicle_id": vehicle.id,
                        "old_plate": vehicle.plate_number,
                        "new_plate": clean_new_plate,
                        "new_vehicle_type": new_vehicle_type,
                    },
                    reason=reason.strip(),
                )
                db.refresh(req)
                return req
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def list_my_requests(self, db: Session, account_id: int) -> list[VehiclePlateChangeRequest]:
        return self.plate_repo.list_by_account(db, account_id)

    def admin_list_requests(
        self,
        db: Session,
        *,
        status: str | None = None,
        limit: int = 100,
    ) -> list[VehiclePlateChangeRequest]:
        return self.plate_repo.list_all(db, status=status, limit=limit)

    def admin_review_request(
        self,
        db: Session,
        *,
        admin_account_id: int,
        request_id: int,
        decision: str,
        review_note: str | None = None,
    ) -> VehiclePlateChangeRequest:
        try:
            with begin_immediate(db):
                req = self.plate_repo.get_by_id(db, request_id)
                if req is None:
                    raise NotFoundError("Plate change request not found.", code="REQUEST_NOT_FOUND")
                if req.status != "pending":
                    raise ConflictError("Plate change request has already been reviewed.")

                vehicle = self.vehicle_repo.get_by_id(db, req.vehicle_id)
                if vehicle is None:
                    raise NotFoundError("Vehicle not found.", code="VEHICLE_NOT_FOUND")

                before = {
                    "plate_number": vehicle.plate_number,
                    "vehicle_type": vehicle.vehicle_type,
                }
                if decision == "approved":
                    existing_plate = self.vehicle_repo.get_active_by_plate(db, req.new_plate_number)
                    if existing_plate is not None and existing_plate.id != vehicle.id:
                        raise ConflictError(
                            "New plate number is already registered to another active vehicle.",
                            code="DUPLICATE_ACTIVE_PLATE",
                        )
                    if self.vehicle_repo.has_conflicting_session(db, vehicle.id):
                        raise ConflictError(
                            "Cannot approve plate change while vehicle has an open/unpaid session.",
                            code="CONFLICTING_SESSION",
                        )
                    if self.vehicle_repo.has_conflicting_booking(db, vehicle.id):
                        raise ConflictError(
                            "Cannot approve plate change while vehicle has an active booking.",
                            code="CONFLICTING_BOOKING",
                        )
                    vehicle.plate_number = req.new_plate_number
                    vehicle.vehicle_type = req.new_vehicle_type

                req.status = decision
                req.reviewed_by_account_id = admin_account_id
                req.review_note = review_note.strip() if review_note else None
                req.reviewed_at = utc_now()
                db.flush()

                self.audit.record(
                    db,
                    actor_account_id=admin_account_id,
                    actor_role="admin",
                    action=f"PLATE_CHANGE_{decision.upper()}",
                    entity_type="vehicle_plate_change_request",
                    entity_id=req.id,
                    before=before,
                    after={
                        "plate_number": vehicle.plate_number,
                        "vehicle_type": vehicle.vehicle_type,
                        "request_status": req.status,
                    },
                    reason=req.review_note,
                )
                self.notifications.notify(
                    db,
                    account_id=req.requested_by_account_id,
                    category="plate_change",
                    title=f"Yêu cầu đổi biển số đã {decision}",
                    message=f"Yêu cầu đổi sang biển số {req.new_plate_number} đã được {decision}.",
                    reference_type="vehicle_plate_change_request",
                    reference_id=req.id,
                )
                db.refresh(req)
                return req
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc
