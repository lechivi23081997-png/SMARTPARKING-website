"""Repositories for parking_zones, parking_slots, parking_maps, and parking_map_elements."""

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models.parking import ParkingMap, ParkingMapElement, ParkingSlot, ParkingZone


class ParkingRepository:
    """Data access helpers for zones, slots, capacities, maps, and map elements."""

    def get_zone_by_id(self, db: Session, zone_id: int) -> ParkingZone | None:
        return db.get(ParkingZone, zone_id)

    def list_active_zones(self, db: Session) -> list[ParkingZone]:
        return list(
            db.scalars(
                select(ParkingZone)
                .where(ParkingZone.is_active == 1)
                .order_by(ParkingZone.id.asc())
            )
        )

    def add_zone(self, db: Session, zone: ParkingZone) -> ParkingZone:
        db.add(zone)
        db.flush()
        return zone

    def get_slot_by_id(self, db: Session, slot_id: int) -> ParkingSlot | None:
        return db.get(ParkingSlot, slot_id)

    def list_slots(
        self,
        db: Session,
        *,
        zone_id: int | None = None,
        status: str | None = None,
        active_only: bool = True,
    ) -> list[ParkingSlot]:
        stmt = select(ParkingSlot)
        if active_only:
            stmt = stmt.where(ParkingSlot.is_active == 1)
        if zone_id is not None:
            stmt = stmt.where(ParkingSlot.zone_id == zone_id)
        if status is not None:
            stmt = stmt.where(ParkingSlot.status == status)
        stmt = stmt.order_by(ParkingSlot.zone_id.asc(), ParkingSlot.code.asc())
        return list(db.scalars(stmt))

    def add_slot(self, db: Session, slot: ParkingSlot) -> ParkingSlot:
        db.add(slot)
        db.flush()
        return slot

    def get_zone_capacity_summaries(self, db: Session) -> list[dict[str, object]]:
        """Return aggregate slot counts per active zone without exposing individual slot IDs or plates."""
        stmt = (
            select(
                ParkingZone.id.label("zone_id"),
                ParkingZone.code,
                ParkingZone.name,
                ParkingZone.vehicle_type,
                ParkingZone.floor,
                func.count(ParkingSlot.id).label("total_slots"),
                func.coalesce(
                    func.sum(case((ParkingSlot.status == "available", 1), else_=0)),
                    0,
                ).label("available_slots"),
                func.coalesce(
                    func.sum(case((ParkingSlot.status == "occupied", 1), else_=0)),
                    0,
                ).label("occupied_slots"),
                func.coalesce(
                    func.sum(case((ParkingSlot.status == "reserved", 1), else_=0)),
                    0,
                ).label("reserved_slots"),
                func.coalesce(
                    func.sum(
                        case(
                            (ParkingSlot.status.in_(("blocked", "maintenance")), 1),
                            else_=0,
                        )
                    ),
                    0,
                ).label("blocked_slots"),
            )
            .outerjoin(
                ParkingSlot,
                (ParkingSlot.zone_id == ParkingZone.id) & (ParkingSlot.is_active == 1),
            )
            .where(ParkingZone.is_active == 1)
            .group_by(ParkingZone.id)
            .order_by(ParkingZone.id.asc())
        )
        rows = db.execute(stmt).mappings().all()
        return [
            {
                "zone_id": int(r["zone_id"]),
                "code": str(r["code"]),
                "name": str(r["name"]),
                "vehicle_type": str(r["vehicle_type"]),
                "floor": str(r["floor"]),
                "total_slots": int(r["total_slots"]),
                "available_slots": int(r["available_slots"]),
                "occupied_slots": int(r["occupied_slots"]),
                "reserved_slots": int(r["reserved_slots"]),
                "blocked_slots": int(r["blocked_slots"]),
            }
            for r in rows
        ]

    def find_allocatable_slots(
        self,
        db: Session,
        *,
        vehicle_type: str,
        zone_id: int | None = None,
    ) -> list[ParkingSlot]:
        """Return candidate available active slots matching vehicle_type, ordered by slot ID."""
        stmt = (
            select(ParkingSlot)
            .join(ParkingZone, ParkingZone.id == ParkingSlot.zone_id)
            .where(
                ParkingZone.is_active == 1,
                ParkingZone.vehicle_type == vehicle_type,
                ParkingSlot.is_active == 1,
                ParkingSlot.status == "available",
            )
        )
        if zone_id is not None:
            stmt = stmt.where(ParkingSlot.zone_id == zone_id)
        stmt = stmt.order_by(ParkingSlot.id.asc())
        return list(db.scalars(stmt))

    def list_maps(
        self,
        db: Session,
        *,
        active_only: bool = False,
        floor: str | None = None,
    ) -> list[ParkingMap]:
        stmt = select(ParkingMap)
        if active_only:
            stmt = stmt.where(ParkingMap.is_active == 1)
        if floor is not None:
            stmt = stmt.where(ParkingMap.floor == floor)
        stmt = stmt.order_by(ParkingMap.floor.asc(), ParkingMap.id.desc())
        return list(db.scalars(stmt))

    def get_map_by_id(self, db: Session, map_id: int) -> ParkingMap | None:
        return db.get(ParkingMap, map_id)

    def add_map(self, db: Session, parking_map: ParkingMap) -> ParkingMap:
        db.add(parking_map)
        db.flush()
        return parking_map

    def list_map_elements(self, db: Session, map_id: int) -> list[ParkingMapElement]:
        return list(
            db.scalars(
                select(ParkingMapElement)
                .where(ParkingMapElement.map_id == map_id)
                .order_by(ParkingMapElement.id.asc())
            )
        )

    def replace_map_elements(
        self,
        db: Session,
        map_id: int,
        elements: list[ParkingMapElement],
    ) -> list[ParkingMapElement]:
        existing = self.list_map_elements(db, map_id)
        for item in existing:
            db.delete(item)
        db.flush()
        for el in elements:
            el.map_id = map_id
            db.add(el)
        db.flush()
        return elements
