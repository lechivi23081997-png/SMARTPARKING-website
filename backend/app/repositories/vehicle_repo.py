"""Repositories for vehicles, plate change requests, and conflict checks."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.operations import Booking, ParkingSession
from app.models.vehicles import Vehicle, VehiclePlateChangeRequest


class VehicleRepository:
    """Data access helpers for vehicles and ownership/conflict checks."""

    def get_by_id(self, db: Session, vehicle_id: int) -> Vehicle | None:
        return db.get(Vehicle, vehicle_id)

    def get_active_by_account(self, db: Session, account_id: int) -> Vehicle | None:
        return db.scalar(
            select(Vehicle).where(Vehicle.account_id == account_id, Vehicle.is_active == 1)
        )

    def get_active_by_plate(self, db: Session, plate_number: str) -> Vehicle | None:
        return db.scalar(
            select(Vehicle).where(Vehicle.plate_number == plate_number, Vehicle.is_active == 1)
        )

    def add(self, db: Session, vehicle: Vehicle) -> Vehicle:
        db.add(vehicle)
        db.flush()
        return vehicle

    def has_conflicting_session(self, db: Session, vehicle_id: int) -> bool:
        row = db.scalar(
            select(ParkingSession.id)
            .where(
                ParkingSession.vehicle_id == vehicle_id,
                ParkingSession.status.in_(("active", "paid_waiting_exit", "exited_unpaid")),
            )
            .limit(1)
        )
        return row is not None

    def has_conflicting_booking(self, db: Session, vehicle_id: int) -> bool:
        row = db.scalar(
            select(Booking.id)
            .where(
                Booking.vehicle_id == vehicle_id,
                Booking.status.in_(("pending", "confirmed", "checked_in")),
            )
            .limit(1)
        )
        return row is not None


class PlateChangeRepository:
    """Data access helpers for vehicle_plate_change_requests."""

    def get_by_id(self, db: Session, request_id: int) -> VehiclePlateChangeRequest | None:
        return db.get(VehiclePlateChangeRequest, request_id)

    def list_by_account(self, db: Session, account_id: int) -> list[VehiclePlateChangeRequest]:
        return list(
            db.scalars(
                select(VehiclePlateChangeRequest)
                .where(VehiclePlateChangeRequest.requested_by_account_id == account_id)
                .order_by(VehiclePlateChangeRequest.created_at.desc())
            )
        )

    def list_all(
        self,
        db: Session,
        *,
        status: str | None = None,
        limit: int = 100,
    ) -> list[VehiclePlateChangeRequest]:
        stmt = select(VehiclePlateChangeRequest)
        if status is not None:
            stmt = stmt.where(VehiclePlateChangeRequest.status == status)
        stmt = stmt.order_by(VehiclePlateChangeRequest.created_at.desc()).limit(limit)
        return list(db.scalars(stmt))

    def add(self, db: Session, req: VehiclePlateChangeRequest) -> VehiclePlateChangeRequest:
        db.add(req)
        db.flush()
        return req
