"""Vehicle registration and Admin walk-in vehicle claim service."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import begin_immediate
from app.core.exceptions import BadRequestError, ConflictError, NotFoundError, map_integrity_error
from app.models.vehicles import Vehicle
from app.repositories.account_repo import AccountRepository
from app.repositories.vehicle_repo import VehicleRepository
from app.services.audit_log_service import AuditLogService
from app.services.notification_service import NotificationService


def normalize_plate(plate_number: str) -> str:
    """Normalize license plate to uppercase without leading/trailing whitespace."""
    return " ".join(plate_number.strip().upper().split())


class VehicleService:
    """Manages User vehicles (1 active per User) and Admin walk-in vehicle claiming."""

    def __init__(
        self,
        repo: VehicleRepository | None = None,
        account_repo: AccountRepository | None = None,
        audit: AuditLogService | None = None,
        notifications: NotificationService | None = None,
    ) -> None:
        self.repo = repo or VehicleRepository()
        self.account_repo = account_repo or AccountRepository()
        self.audit = audit or AuditLogService()
        self.notifications = notifications or NotificationService()

    def get_my_vehicle(self, db: Session, account_id: int) -> Vehicle:
        vehicle = self.repo.get_active_by_account(db, account_id)
        if vehicle is None:
            raise NotFoundError("No active registered vehicle found.", code="VEHICLE_NOT_FOUND")
        return vehicle

    def register_my_vehicle(
        self,
        db: Session,
        *,
        account_id: int,
        plate_number: str,
        vehicle_type: str,
        brand: str | None = None,
        model: str | None = None,
        color: str | None = None,
    ) -> Vehicle:
        clean_plate = normalize_plate(plate_number)
        try:
            with begin_immediate(db):
                if self.repo.get_active_by_account(db, account_id) is not None:
                    raise ConflictError(
                        "Mỗi tài khoản hiện chỉ hỗ trợ tối đa 1 phương tiện. Tính năng thêm phương tiện sẽ mở ở phiên bản sau.",
                        code="USER_VEHICLE_LIMIT_REACHED",
                    )
                existing_plate = self.repo.get_active_by_plate(db, clean_plate)
                if existing_plate is not None:
                    if existing_plate.account_id is None:
                        raise ConflictError(
                            "Plate exists as walk-in vehicle; Admin ownership claim required.",
                            code="WALKIN_VEHICLE_CLAIM_REQUIRED",
                        )
                    raise ConflictError(
                        "Plate number is already registered to another active vehicle.",
                        code="DUPLICATE_ACTIVE_PLATE",
                    )

                vehicle = Vehicle(
                    account_id=account_id,
                    plate_number=clean_plate,
                    vehicle_type=vehicle_type,
                    brand=brand.strip() if brand else None,
                    model=model.strip() if model else None,
                    color=color.strip() if color else None,
                    is_active=1,
                )
                self.repo.add(db, vehicle)
                self.audit.record(
                    db,
                    actor_account_id=account_id,
                    actor_role="user",
                    action="VEHICLE_REGISTERED",
                    entity_type="vehicle",
                    entity_id=vehicle.id,
                    after={"plate_number": clean_plate, "vehicle_type": vehicle_type},
                )
                db.refresh(vehicle)
                return vehicle
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def admin_claim_walkin_vehicle(
        self,
        db: Session,
        *,
        admin_account_id: int,
        vehicle_id: int,
        target_account_id: int,
        ownership_verified: bool,
        reason: str,
    ) -> Vehicle:
        if not ownership_verified:
            raise BadRequestError(
                "Ownership of the walk-in plate must be verified before linking.",
                code="OWNERSHIP_NOT_VERIFIED",
            )

        try:
            with begin_immediate(db):
                vehicle = self.repo.get_by_id(db, vehicle_id)
                if vehicle is None or vehicle.is_active != 1:
                    raise NotFoundError("Active vehicle not found.", code="VEHICLE_NOT_FOUND")
                if vehicle.account_id is not None:
                    raise ConflictError(
                        "Vehicle is already linked to a user account.",
                        code="VEHICLE_ALREADY_OWNED",
                    )

                target_account = self.account_repo.get_account_by_id(db, target_account_id)
                if target_account is None or target_account.status != "active":
                    raise NotFoundError("Active target account not found.", code="ACCOUNT_NOT_FOUND")

                if self.repo.get_active_by_account(db, target_account_id) is not None:
                    raise ConflictError(
                        "Target user already has another active vehicle.",
                        code="USER_VEHICLE_LIMIT_REACHED",
                    )
                if self.repo.has_conflicting_session(db, vehicle.id):
                    raise ConflictError(
                        "Cannot claim walk-in vehicle while an active/unpaid session exists.",
                        code="CONFLICTING_SESSION",
                    )
                if self.repo.has_conflicting_booking(db, vehicle.id):
                    raise ConflictError(
                        "Cannot claim walk-in vehicle while a booking conflict exists.",
                        code="CONFLICTING_BOOKING",
                    )

                before = {"account_id": None, "plate_number": vehicle.plate_number}
                vehicle.account_id = target_account_id
                db.flush()

                self.audit.record(
                    db,
                    actor_account_id=admin_account_id,
                    actor_role="admin",
                    action="WALKIN_VEHICLE_CLAIMED",
                    entity_type="vehicle",
                    entity_id=vehicle.id,
                    before=before,
                    after={"account_id": target_account_id, "plate_number": vehicle.plate_number},
                    reason=reason,
                )
                self.notifications.notify(
                    db,
                    account_id=target_account_id,
                    category="plate_change",
                    title="Phương tiện đã được liên kết",
                    message=f"Xe biển số {vehicle.plate_number} đã được Admin xác minh và gắn vào tài khoản.",
                    reference_type="vehicle",
                    reference_id=vehicle.id,
                )
                db.refresh(vehicle)
                return vehicle
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc
