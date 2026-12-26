"""Idempotent demo dataset seeder for a 16-slot Smart Parking lot (dev/thesis demo only)."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys

from sqlalchemy import select

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.core.database import SessionLocal, begin_immediate, bootstrap_sqlite_wal, engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models.accounts import Account, Role, UserProfile  # noqa: E402
from app.models.devices import Camera, Device  # noqa: E402
from app.models.parking import ParkingSlot, ParkingZone  # noqa: E402
from app.models.pricing import PricingConfig  # noqa: E402
from app.models.vehicles import Vehicle  # noqa: E402
from app.services.audit_log_service import AuditLogService  # noqa: E402

DEMO_ACCOUNTS = (
    ("admin", "0900000001", "Quản trị viên Demo", "admin.demo@smartparking.local"),
    ("operator", "0900000002", "Nhân viên trực cổng Demo", "operator.demo@smartparking.local"),
    ("user", "0900000003", "Tài xế Demo", "user.demo@smartparking.local"),
)

DEMO_ZONES = (
    ("CAR-A", "Khu Ô tô A", "car", "1", [f"A{i:02d}" for i in range(1, 9)]),
    ("MOTO-B", "Khu Xe máy B", "motorbike", "G", [f"B{i:02d}" for i in range(1, 9)]),
)

DEMO_DEVICES = (
    ("GATE-IN-BARRIER", "Barie cổng vào chính", "barrier", "in", "smartparking/devices/GATE-IN-BARRIER/commands"),
    ("GATE-OUT-BARRIER", "Barie cổng ra chính", "barrier", "out", "smartparking/devices/GATE-OUT-BARRIER/commands"),
    ("CAM-IN-01", "Camera AI làn vào 01", "camera", "in", "smartparking/devices/CAM-IN-01/events"),
    ("CAM-OUT-01", "Camera AI làn ra 01", "camera", "out", "smartparking/devices/CAM-OUT-01/events"),
    ("LOOP-IN-01", "Cảm biến vòng từ làn vào", "loop_sensor", "in", "smartparking/devices/LOOP-IN-01/events"),
    ("LOOP-OUT-01", "Cảm biến vòng từ làn ra", "loop_sensor", "out", "smartparking/devices/LOOP-OUT-01/events"),
)


def seed_demo_data(
    *,
    session_factory=SessionLocal,
    demo_password: str = "DemoPass@123",
) -> dict[str, int]:
    """Idempotently seed 3 demo accounts, 1 vehicle, 2 zones (16 slots), default pricing, 6 devices & 2 cameras."""
    if len(demo_password) < 8:
        raise ValueError("Demo password must be at least 8 characters.")

    created = {
        "accounts": 0,
        "vehicles": 0,
        "zones": 0,
        "slots": 0,
        "pricing": 0,
        "devices": 0,
        "cameras": 0,
    }
    audit = AuditLogService()
    password_hash = hash_password(demo_password)
    effective_from = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)

    with session_factory() as db:
        with begin_immediate(db):
            roles = {
                r.code: r
                for r in db.scalars(select(Role)).all()
            }
            for required_role in ("admin", "operator", "user"):
                if required_role not in roles:
                    raise RuntimeError(
                        f"Role {required_role!r} is missing. Run 'alembic upgrade head' first."
                    )

            # 1. Accounts & Profiles
            account_by_phone: dict[str, Account] = {}
            for role_code, phone, full_name, email in DEMO_ACCOUNTS:
                acc = db.scalar(
                    select(Account).where(Account.phone == phone, Account.deleted_at.is_(None))
                )
                if acc is None:
                    acc = Account(
                        role_id=roles[role_code].id,
                        phone=phone,
                        email=email,
                        password_hash=password_hash,
                        status="active",
                    )
                    db.add(acc)
                    db.flush()
                    db.add(UserProfile(account_id=acc.id, full_name=full_name))
                    db.flush()
                    created["accounts"] += 1
                account_by_phone[phone] = acc

            # 2. Sample registered car for demo user
            demo_user = account_by_phone["0900000003"]
            existing_user_veh = db.scalar(
                select(Vehicle).where(Vehicle.account_id == demo_user.id, Vehicle.is_active == 1)
            )
            existing_plate = db.scalar(
                select(Vehicle).where(Vehicle.plate_number == "51A-123.45", Vehicle.is_active == 1)
            )
            if existing_user_veh is None and existing_plate is None:
                db.add(
                    Vehicle(
                        account_id=demo_user.id,
                        plate_number="51A-123.45",
                        vehicle_type="car",
                        brand="Toyota",
                        model="Vios",
                        color="White",
                        is_active=1,
                    )
                )
                db.flush()
                created["vehicles"] += 1

            # 3. Zones (2) & Slots (16: A01-A08, B01-B08)
            for zone_code, zone_name, vtype, floor, slot_codes in DEMO_ZONES:
                zone = db.scalar(select(ParkingZone).where(ParkingZone.code == zone_code))
                if zone is None:
                    zone = ParkingZone(
                        code=zone_code,
                        name=zone_name,
                        vehicle_type=vtype,
                        floor=floor,
                        description=f"Khu vực mẫu {zone_name} (8 ô)",
                        is_active=1,
                    )
                    db.add(zone)
                    db.flush()
                    created["zones"] += 1

                for scode in slot_codes:
                    slot = db.scalar(
                        select(ParkingSlot).where(
                            ParkingSlot.zone_id == zone.id,
                            ParkingSlot.code == scode,
                        )
                    )
                    if slot is None:
                        db.add(
                            ParkingSlot(
                                zone_id=zone.id,
                                code=scode,
                                slot_type="standard",
                                status="available",
                                is_active=1,
                            )
                        )
                        created["slots"] += 1
                db.flush()

            # 4. Default pricing configs (MVP: minimum_fee=NULL, daily_max=NULL, overnight=NULL)
            demo_admin = account_by_phone["0900000001"]
            default_pricings = (
                ("car", "Bảng giá Ô tô mặc định (MVP)", 60, 20000, 30, 10000),
                ("motorbike", "Bảng giá Xe máy mặc định (MVP)", 60, 5000, 60, 3000),
            )
            for vtype, name, base_min, base_fee, extra_min, extra_fee in default_pricings:
                exists = db.scalar(
                    select(PricingConfig).where(
                        PricingConfig.zone_id.is_(None),
                        PricingConfig.vehicle_type == vtype,
                        PricingConfig.is_active == 1,
                    )
                )
                if exists is None:
                    db.add(
                        PricingConfig(
                            zone_id=None,
                            vehicle_type=vtype,
                            name=name,
                            base_minutes=base_min,
                            base_fee_vnd=base_fee,
                            extra_unit_minutes=extra_min,
                            extra_unit_fee_vnd=extra_fee,
                            grace_period_minutes=15,
                            minimum_fee_vnd=None,
                            daily_max_fee_vnd=None,
                            overnight_fee_vnd=None,
                            effective_from=effective_from,
                            effective_to=None,
                            is_active=1,
                            created_by_account_id=demo_admin.id,
                        )
                    )
                    created["pricing"] += 1
            db.flush()

            # 5. Gate devices (6) & Camera AI configs (2)
            for dev_code, dev_name, dev_type, lane, topic in DEMO_DEVICES:
                dev = db.scalar(select(Device).where(Device.device_code == dev_code))
                if dev is None:
                    dev = Device(
                        device_code=dev_code,
                        name=dev_name,
                        device_type=dev_type,
                        zone_id=None,
                        lane_direction=lane,
                        mqtt_topic=topic,
                        status="online",
                        firmware_version="demo-1.0.0",
                    )
                    db.add(dev)
                    db.flush()
                    created["devices"] += 1

                if dev.device_type == "camera":
                    cam = db.scalar(select(Camera).where(Camera.device_id == dev.id))
                    if cam is None:
                        stream_slug = dev_code.lower()
                        db.add(
                            Camera(
                                device_id=dev.id,
                                stream_url=f"rtsp://127.0.0.1:8554/{stream_slug}",
                                resolution="1280x720",
                                fps=15,
                                ai_enabled=1,
                                confidence_threshold=0.85,
                            )
                        )
                        db.flush()
                        created["cameras"] += 1

            if any(v > 0 for v in created.values()):
                audit.record(
                    db,
                    actor_account_id=None,
                    actor_role="system",
                    action="DEMO_SEED_APPLIED",
                    entity_type="system",
                    entity_id="seed_demo",
                    after=created,
                    reason="Idempotent 16-slot demo seed executed via backend/scripts/seed_demo.py",
                )

    return created


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Idempotently seed a 16-slot Smart Parking demo dataset (dev/thesis demo only)."
    )
    parser.add_argument(
        "--password",
        default="DemoPass@123",
        help="Password assigned to newly created demo accounts (min 8 chars, default: DemoPass@123).",
    )
    parser.add_argument(
        "--allow-production",
        action="store_true",
        help="Explicitly allow running demo seed when ENVIRONMENT=production.",
    )
    args = parser.parse_args()

    settings = get_settings()
    if settings.ENVIRONMENT.strip().lower() == "production" and not args.allow_production:
        print(
            "Refusing to run demo seed in production without --allow-production.",
            file=sys.stderr,
        )
        return 1

    bootstrap_sqlite_wal(engine)
    created = seed_demo_data(demo_password=args.password)
    print("Demo seed completed (idempotent). Newly created records:")
    for key, count in created.items():
        print(f"  - {key}: {count}")
    print("Demo accounts (if newly created): admin=0900000001, operator=0900000002, user=0900000003")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
