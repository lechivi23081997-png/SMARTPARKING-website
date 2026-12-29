"""Stage 03C.3 tests for Parking, Maps, Pricing, Booking, Walk-in, and BookingExpiryWorker."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import tempfile
import unittest

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import BACKEND_ROOT, get_settings
from app.core.database import begin_immediate, bootstrap_sqlite_wal, create_sqlite_engine, get_db
from app.core.security import hash_password
from app.main import app
from app.models.accounts import Account, Role, UserProfile
from app.models.operations import ParkingSession
from app.models.parking import ParkingSlot
from app.models.pricing import PricingConfig
from app.models.vehicles import Vehicle
from app.services.pricing_service import PricingService
from app.workers.booking_expiry_worker import BookingExpiryWorker


class Stage03C3ParkingBookingWalkinTestCase(unittest.TestCase):
    """Comprehensive Stage 03C.3 service, worker, and FastAPI TestClient/RBAC suite."""

    TEST_JWT_SECRET = "test-stage-03c3-ephemeral-signing-key-32bytes!"

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_stage_03c3.db"
        self._prev_sqlite_path = os.environ.get("SQLITE_DB_PATH")
        self._prev_jwt_secret = os.environ.get("JWT_SECRET_KEY")

        os.environ["SQLITE_DB_PATH"] = str(self.db_path)
        os.environ["JWT_SECRET_KEY"] = self.TEST_JWT_SECRET
        get_settings.cache_clear()

        self.alembic_cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
        self.alembic_cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
        command.upgrade(self.alembic_cfg, "head")

        self.engine = create_sqlite_engine(f"sqlite+pysqlite:///{self.db_path.as_posix()}")
        bootstrap_sqlite_wal(self.engine)
        self.SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

        def override_get_db() -> Generator[Session, None, None]:
            db = self.SessionFactory()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.engine.dispose()

        if self._prev_sqlite_path is None:
            os.environ.pop("SQLITE_DB_PATH", None)
        else:
            os.environ["SQLITE_DB_PATH"] = self._prev_sqlite_path

        if self._prev_jwt_secret is None:
            os.environ.pop("JWT_SECRET_KEY", None)
        else:
            os.environ["JWT_SECRET_KEY"] = self._prev_jwt_secret

        get_settings.cache_clear()
        self.tmpdir.cleanup()

    @staticmethod
    def _auth_headers(token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def _create_admin(self, phone: str = "0999111000", password: str = "AdminPass!123") -> tuple[int, str]:
        with self.SessionFactory() as db:
            with begin_immediate(db):
                role_admin = db.query(Role).filter_by(code="admin").one()
                acc = Account(
                    role_id=role_admin.id,
                    phone=phone,
                    password_hash=hash_password(password),
                    status="active",
                )
                db.add(acc)
                db.flush()
                db.add(UserProfile(account_id=acc.id, full_name="Admin 03C3"))
                db.flush()
                admin_id = acc.id
        resp = self.client.post("/api/v1/auth/login", json={"phone": phone, "password": password})
        self.assertEqual(resp.status_code, 200, resp.text)
        return admin_id, resp.json()["access_token"]

    def _create_operator(self, admin_token: str, phone: str = "0988111000") -> tuple[int, str]:
        resp = self.client.post(
            "/api/v1/admin/operators",
            headers=self._auth_headers(admin_token),
            json={"phone": phone, "password": "OpPass!123", "full_name": "Gate Operator"},
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        op_id = resp.json()["id"]
        login = self.client.post("/api/v1/auth/login", json={"phone": phone, "password": "OpPass!123"})
        self.assertEqual(login.status_code, 200)
        return op_id, login.json()["access_token"]

    def _register_user(self, phone: str, full_name: str = "Test Driver") -> tuple[int, str]:
        resp = self.client.post(
            "/api/v1/auth/register",
            json={"phone": phone, "password": "UserPass!123", "full_name": full_name},
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        return resp.json()["account"]["id"], resp.json()["access_token"]

    def test_01_public_endpoints_admin_governance_maps_and_pricing_priority(self) -> None:
        _admin_id, admin_token = self._create_admin()
        _op_id, op_token = self._create_operator(admin_token)
        _u_id, user_token = self._register_user("0911000001")

        # Guest cannot access authenticated parking, booking, or gate endpoints
        self.assertEqual(self.client.get("/api/v1/parking/slots").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/bookings/me").status_code, 401)
        self.assertEqual(
            self.client.post(
                "/api/v1/gates/walk-in/entry",
                json={"plate_number": "51A-111.11", "vehicle_type": "car"},
            ).status_code,
            401,
        )

        # Operator and User cannot mutate parking zones, maps, or pricing -> 403
        for tok in (user_token, op_token):
            self.assertEqual(
                self.client.post(
                    "/api/v1/admin/parking/zones",
                    headers=self._auth_headers(tok),
                    json={"code": "A", "name": "Car Zone A", "vehicle_type": "car", "floor": "1"},
                ).status_code,
                403,
            )
            self.assertEqual(
                self.client.post(
                    "/api/v1/admin/pricing",
                    headers=self._auth_headers(tok),
                    json={
                        "vehicle_type": "car",
                        "name": "Standard Car",
                        "base_minutes": 120,
                        "base_fee_vnd": 20000,
                        "extra_unit_minutes": 60,
                        "extra_unit_fee_vnd": 15000,
                        "effective_from": "2026-01-01T00:00:00Z",
                    },
                ).status_code,
                403,
            )

        # Admin creates Zone A (car) and Slot A-01
        z_resp = self.client.post(
            "/api/v1/admin/parking/zones",
            headers=self._auth_headers(admin_token),
            json={"code": "A", "name": "Car Zone A", "vehicle_type": "car", "floor": "1"},
        )
        self.assertEqual(z_resp.status_code, 201, z_resp.text)
        zone_a_id = z_resp.json()["id"]

        s_resp = self.client.post(
            "/api/v1/admin/parking/slots",
            headers=self._auth_headers(admin_token),
            json={"zone_id": zone_a_id, "code": "A-01", "slot_type": "standard"},
        )
        self.assertEqual(s_resp.status_code, 201, s_resp.text)
        slot_id = s_resp.json()["id"]

        # Public Guest summary aggregates without exposing slot IDs, slot codes, or plates
        summary = self.client.get("/api/v1/public/zones-summary")
        self.assertEqual(summary.status_code, 200)
        self.assertEqual(len(summary.json()), 1)
        row = summary.json()[0]
        self.assertEqual(row["code"], "A")
        self.assertEqual(row["total_slots"], 1)
        self.assertEqual(row["available_slots"], 1)
        self.assertNotIn("A-01", str(row))
        self.assertNotIn("slot_id", row)

        # Map validation: element_type='slot' without slot_id -> 422; duplicate active floor -> 409
        bad_map = self.client.post(
            "/api/v1/admin/parking/maps",
            headers=self._auth_headers(admin_token),
            json={
                "name": "Bad Floor 1",
                "floor": "1",
                "width_px": 1000,
                "height_px": 600,
                "elements": [{"element_type": "slot", "x": 10, "y": 10, "width": 50, "height": 80}],
            },
        )
        self.assertEqual(bad_map.status_code, 422)

        ok_map = self.client.post(
            "/api/v1/admin/parking/maps",
            headers=self._auth_headers(admin_token),
            json={
                "name": "Floor 1 Active",
                "floor": "1",
                "width_px": 1000,
                "height_px": 600,
                "is_active": 1,
                "elements": [
                    {"element_type": "slot", "slot_id": slot_id, "label": "A-01", "x": 20, "y": 20, "width": 60, "height": 100},
                    {"element_type": "gate_in", "label": "IN", "x": 0, "y": 200, "width": 40, "height": 60},
                ],
            },
        )
        self.assertEqual(ok_map.status_code, 201, ok_map.text)
        map_id = ok_map.json()["id"]
        self.assertEqual(ok_map.json()["version"], 1)
        self.assertEqual(len(ok_map.json()["elements"]), 2)

        dup_active_map = self.client.post(
            "/api/v1/admin/parking/maps",
            headers=self._auth_headers(admin_token),
            json={"name": "Floor 1 Second", "floor": "1", "width_px": 1000, "height_px": 600, "is_active": 1},
        )
        self.assertEqual(dup_active_map.status_code, 409)

        upd_map = self.client.put(
            f"/api/v1/admin/parking/maps/{map_id}",
            headers=self._auth_headers(admin_token),
            json={"name": "Floor 1 v2"},
        )
        self.assertEqual(upd_map.status_code, 200)
        self.assertEqual(upd_map.json()["version"], 2)

        # MVP pricing rejects non-NULL minimum/daily/overnight caps -> 400
        bad_pricing = self.client.post(
            "/api/v1/admin/pricing",
            headers=self._auth_headers(admin_token),
            json={
                "vehicle_type": "car",
                "name": "Disallowed Cap",
                "base_minutes": 120,
                "base_fee_vnd": 20000,
                "extra_unit_minutes": 60,
                "extra_unit_fee_vnd": 15000,
                "daily_max_fee_vnd": 150000,
                "effective_from": "2026-01-01T00:00:00Z",
            },
        )
        self.assertEqual(bad_pricing.status_code, 400)
        self.assertEqual(bad_pricing.json()["code"], "MVP_PRICING_POLICY_LOCKED")

        # Create default car pricing (zone_id=None) + zone A pricing (zone_id=zone_a_id)
        p_default = self.client.post(
            "/api/v1/admin/pricing",
            headers=self._auth_headers(admin_token),
            json={
                "vehicle_type": "car",
                "name": "Default Car",
                "base_minutes": 120,
                "base_fee_vnd": 20000,
                "extra_unit_minutes": 60,
                "extra_unit_fee_vnd": 10000,
                "effective_from": "2026-01-01T00:00:00Z",
            },
        )
        self.assertEqual(p_default.status_code, 201)

        p_zone = self.client.post(
            "/api/v1/admin/pricing",
            headers=self._auth_headers(admin_token),
            json={
                "zone_id": zone_a_id,
                "vehicle_type": "car",
                "name": "Zone A VIP Car",
                "base_minutes": 120,
                "base_fee_vnd": 30000,
                "extra_unit_minutes": 60,
                "extra_unit_fee_vnd": 15000,
                "effective_from": "2026-01-01T00:00:00Z",
            },
        )
        self.assertEqual(p_zone.status_code, 201)

        # Overlapping open pricing for same zone+vehicle -> 409
        p_overlap = self.client.post(
            "/api/v1/admin/pricing",
            headers=self._auth_headers(admin_token),
            json={
                "zone_id": zone_a_id,
                "vehicle_type": "car",
                "name": "Overlap Zone A",
                "base_minutes": 60,
                "base_fee_vnd": 10000,
                "extra_unit_minutes": 60,
                "extra_unit_fee_vnd": 5000,
                "effective_from": "2026-02-01T00:00:00Z",
            },
        )
        self.assertEqual(p_overlap.status_code, 409)

        with self.SessionFactory() as db:
            resolved_zone = PricingService().resolve_effective_pricing(
                db, vehicle_type="car", zone_id=zone_a_id
            )
            self.assertEqual(resolved_zone.name, "Zone A VIP Car")
            resolved_fallback = PricingService().resolve_effective_pricing(
                db, vehicle_type="car", zone_id=9999
            )
            self.assertEqual(resolved_fallback.name, "Default Car")

    def test_02_continuous_pricing_math_no_midnight_reset(self) -> None:
        svc = PricingService()
        t0 = datetime(2026, 5, 1, 22, 0, 0, tzinfo=timezone.utc)
        # 90 min <= 120 base -> base fee
        self.assertEqual(
            svc.calculate_fee(
                base_minutes=120,
                base_fee_vnd=20000,
                extra_unit_minutes=60,
                extra_unit_fee_vnd=15000,
                check_in_at=t0,
                end_at=t0 + timedelta(minutes=90),
            ),
            20000,
        )
        # Crosses 00:00 continuously: 22:00 -> 02:30 = 270 min -> 120 + 150 -> ceil(150/60) = 3 blocks -> 20k + 45k = 65k
        self.assertEqual(
            svc.calculate_fee(
                base_minutes=120,
                base_fee_vnd=20000,
                extra_unit_minutes=60,
                extra_unit_fee_vnd=15000,
                check_in_at=t0,
                end_at=t0 + timedelta(minutes=270),
            ),
            65000,
        )

    def test_03_booking_validations_overlap_session_conflict_cancel_and_expiry_worker(self) -> None:
        _admin_id, admin_token = self._create_admin()
        _u1_id, u1_token = self._register_user("0922000001", "User One")
        _u2_id, u2_token = self._register_user("0922000002", "User Two")

        # Create Zone A (car) with 2 slots + Zone M (motorbike) with 1 slot
        z_car = self.client.post(
            "/api/v1/admin/parking/zones",
            headers=self._auth_headers(admin_token),
            json={"code": "A", "name": "Car A", "vehicle_type": "car", "floor": "1"},
        ).json()
        z_moto = self.client.post(
            "/api/v1/admin/parking/zones",
            headers=self._auth_headers(admin_token),
            json={"code": "M", "name": "Moto M", "vehicle_type": "motorbike", "floor": "G"},
        ).json()
        s_a1 = self.client.post(
            "/api/v1/admin/parking/slots",
            headers=self._auth_headers(admin_token),
            json={"zone_id": z_car["id"], "code": "A-01"},
        ).json()
        s_a2 = self.client.post(
            "/api/v1/admin/parking/slots",
            headers=self._auth_headers(admin_token),
            json={"zone_id": z_car["id"], "code": "A-02"},
        ).json()
        s_m1 = self.client.post(
            "/api/v1/admin/parking/slots",
            headers=self._auth_headers(admin_token),
            json={"zone_id": z_moto["id"], "code": "M-01"},
        ).json()

        # Register vehicles
        v1 = self.client.post(
            "/api/v1/vehicles",
            headers=self._auth_headers(u1_token),
            json={"plate_number": "51A-100.01", "vehicle_type": "car"},
        ).json()
        v2 = self.client.post(
            "/api/v1/vehicles",
            headers=self._auth_headers(u2_token),
            json={"plate_number": "51A-200.02", "vehicle_type": "car"},
        ).json()

        start = (datetime.now(timezone.utc) + timedelta(minutes=10)).replace(microsecond=0)
        end = start + timedelta(hours=2)

        # User 2 cannot book using User 1's vehicle -> 403
        forbid_v = self.client.post(
            "/api/v1/bookings",
            headers=self._auth_headers(u2_token),
            json={
                "vehicle_id": v1["id"],
                "slot_id": s_a1["id"],
                "reserved_start_at": start.isoformat(),
                "reserved_end_at": end.isoformat(),
            },
        )
        self.assertEqual(forbid_v.status_code, 403)

        # Type mismatch (car booking motorbike slot) -> 409
        type_err = self.client.post(
            "/api/v1/bookings",
            headers=self._auth_headers(u1_token),
            json={
                "vehicle_id": v1["id"],
                "slot_id": s_m1["id"],
                "reserved_start_at": start.isoformat(),
                "reserved_end_at": end.isoformat(),
            },
        )
        self.assertEqual(type_err.status_code, 409)

        # User 1 books A-01 successfully; grace_expires_at = +15 min
        bk_ok = self.client.post(
            "/api/v1/bookings",
            headers=self._auth_headers(u1_token),
            json={
                "vehicle_id": v1["id"],
                "slot_id": s_a1["id"],
                "reserved_start_at": start.isoformat(),
                "reserved_end_at": end.isoformat(),
            },
        )
        self.assertEqual(bk_ok.status_code, 201, bk_ok.text)
        bk1_id = bk_ok.json()["id"]
        self.assertEqual(
            bk_ok.json()["grace_expires_at"],
            (start + timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )

        # Overlapping booking on A-01 by User 2 rejected -> 409 OVERLAPPING_BOOKING
        bk_overlap = self.client.post(
            "/api/v1/bookings",
            headers=self._auth_headers(u2_token),
            json={
                "vehicle_id": v2["id"],
                "slot_id": s_a1["id"],
                "reserved_start_at": (start + timedelta(minutes=30)).isoformat(),
                "reserved_end_at": (end + timedelta(minutes=30)).isoformat(),
            },
        )
        self.assertEqual(bk_overlap.status_code, 409)
        self.assertEqual(bk_overlap.json()["code"], "OVERLAPPING_BOOKING")

        # Seed active ParkingSession on A-02 -> future booking on A-02 must be blocked (409)
        with self.SessionFactory() as db:
            with begin_immediate(db):
                pricing = PricingConfig(
                    zone_id=z_car["id"],
                    vehicle_type="car",
                    name="Car Base",
                    base_minutes=60,
                    base_fee_vnd=15000,
                    extra_unit_minutes=60,
                    extra_unit_fee_vnd=10000,
                    effective_from=datetime(2026, 1, 1, tzinfo=timezone.utc),
                    created_by_account_id=_admin_id,
                )
                db.add(pricing)
                db.flush()
                sess = ParkingSession(
                    session_code="SES-OCCUPIED-01",
                    vehicle_id=v2["id"],
                    account_id=_u2_id,
                    slot_id=s_a2["id"],
                    pricing_config_id=pricing.id,
                    snapshot_pricing_name="Car Base",
                    snapshot_base_minutes=60,
                    snapshot_base_fee_vnd=15000,
                    snapshot_extra_unit_minutes=60,
                    snapshot_extra_unit_fee_vnd=10000,
                    snapshot_pricing_json="{}",
                    entry_plate_number="51A-200.02",
                    check_in_at=start,
                    estimated_fee_vnd=0,
                    status="active",
                )
                db.add(sess)

        bk_occupied = self.client.post(
            "/api/v1/bookings",
            headers=self._auth_headers(u1_token),
            json={
                "vehicle_id": v1["id"],
                "slot_id": s_a2["id"],
                "reserved_start_at": (end + timedelta(hours=1)).isoformat(),
                "reserved_end_at": (end + timedelta(hours=3)).isoformat(),
            },
        )
        self.assertEqual(bk_occupied.status_code, 409)
        self.assertEqual(bk_occupied.json()["code"], "SLOT_OCCUPIED_BY_SESSION")

        # BookingExpiryWorker expires overdue booking (> 15m grace window) and notifies user
        expired_count = BookingExpiryWorker().run_once(
            self.SessionFactory,
            now=start + timedelta(minutes=16),
        )
        self.assertEqual(expired_count, 1)

        my_bookings = self.client.get("/api/v1/bookings/me", headers=self._auth_headers(u1_token))
        self.assertEqual(my_bookings.json()[0]["id"], bk1_id)
        self.assertEqual(my_bookings.json()[0]["status"], "expired")

        notifs = self.client.get("/api/v1/notifications", headers=self._auth_headers(u1_token))
        titles = [n["title"] for n in notifs.json()]
        self.assertIn("Đặt chỗ đã hết hạn", titles)

    def test_04_walkin_registered_user_guest_reuse_full_lot_and_unpaid_override(self) -> None:
        admin_id, admin_token = self._create_admin()
        _op_id, op_token = self._create_operator(admin_token)
        u1_id, u1_token = self._register_user("0933000001", "Registered Walkin")

        z_car = self.client.post(
            "/api/v1/admin/parking/zones",
            headers=self._auth_headers(admin_token),
            json={"code": "A", "name": "Car Zone", "vehicle_type": "car", "floor": "1"},
        ).json()
        s_a1 = self.client.post(
            "/api/v1/admin/parking/slots",
            headers=self._auth_headers(admin_token),
            json={"zone_id": z_car["id"], "code": "A-01"},
        ).json()
        self.client.post(
            "/api/v1/admin/pricing",
            headers=self._auth_headers(admin_token),
            json={
                "vehicle_type": "car",
                "name": "Default Car",
                "base_minutes": 120,
                "base_fee_vnd": 20000,
                "extra_unit_minutes": 60,
                "extra_unit_fee_vnd": 15000,
                "effective_from": "2026-01-01T00:00:00Z",
            },
        )
        v1 = self.client.post(
            "/api/v1/vehicles",
            headers=self._auth_headers(u1_token),
            json={"plate_number": "51A-333.33", "vehicle_type": "car"},
        ).json()

        # User cannot invoke operator walk-in gate endpoint -> 403
        self.assertEqual(
            self.client.post(
                "/api/v1/gates/walk-in/entry",
                headers=self._auth_headers(u1_token),
                json={"plate_number": "51A-333.33", "vehicle_type": "car"},
            ).status_code,
            403,
        )

        # Registered user without booking allowed when slot is free; slot stays 'available' before sensor confirmation
        reg_walkin = self.client.post(
            "/api/v1/gates/walk-in/entry",
            headers=self._auth_headers(op_token),
            json={"plate_number": "51a-333.33", "vehicle_type": "car"},
        )
        self.assertEqual(reg_walkin.status_code, 200, reg_walkin.text)
        self.assertFalse(reg_walkin.json()["is_walkin_guest"])
        self.assertEqual(reg_walkin.json()["account_id"], u1_id)
        self.assertEqual(reg_walkin.json()["vehicle_id"], v1["id"])
        self.assertEqual(reg_walkin.json()["allocated_slot_id"], s_a1["id"])

        slots_after = self.client.get("/api/v1/parking/slots", headers=self._auth_headers(op_token)).json()
        self.assertEqual(slots_after[0]["status"], "available")

        # Guest walk-in creates Vehicle(account_id=None); returning guest reuses exact same vehicle_id
        guest1 = self.client.post(
            "/api/v1/gates/walk-in/entry",
            headers=self._auth_headers(op_token),
            json={"plate_number": "30F-888.99", "vehicle_type": "car", "operator_verified": True},
        )
        self.assertEqual(guest1.status_code, 200, guest1.text)
        self.assertTrue(guest1.json()["is_walkin_guest"])
        self.assertIsNone(guest1.json()["account_id"])
        guest_vid = guest1.json()["vehicle_id"]

        guest2 = self.client.post(
            "/api/v1/gates/walk-in/entry",
            headers=self._auth_headers(op_token),
            json={"plate_number": "30f-888.99", "vehicle_type": "car", "operator_verified": True},
        )
        self.assertEqual(guest2.status_code, 200)
        self.assertEqual(guest2.json()["vehicle_id"], guest_vid)

        with self.SessionFactory() as db:
            self.assertEqual(db.query(Vehicle).filter_by(plate_number="30F-888.99").count(), 1)

        # exited_unpaid blocks walk-in unless Operator/Admin overrides with reason
        with self.SessionFactory() as db:
            with begin_immediate(db):
                pricing_row = db.query(PricingConfig).first()
                db.add(
                    ParkingSession(
                        session_code="SES-UNPAID-99",
                        vehicle_id=guest_vid,
                        account_id=None,
                        slot_id=s_a1["id"],
                        pricing_config_id=pricing_row.id,
                        snapshot_pricing_name=pricing_row.name,
                        snapshot_base_minutes=pricing_row.base_minutes,
                        snapshot_base_fee_vnd=pricing_row.base_fee_vnd,
                        snapshot_extra_unit_minutes=pricing_row.extra_unit_minutes,
                        snapshot_extra_unit_fee_vnd=pricing_row.extra_unit_fee_vnd,
                        snapshot_pricing_json="{}",
                        entry_plate_number="30F-888.99",
                        check_in_at=datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc),
                        check_out_at=datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc),
                        estimated_fee_vnd=20000,
                        final_fee_vnd=20000,
                        status="exited_unpaid",
                    )
                )

        blocked_unpaid = self.client.post(
            "/api/v1/gates/walk-in/entry",
            headers=self._auth_headers(op_token),
            json={"plate_number": "30F-888.99", "vehicle_type": "car"},
        )
        self.assertEqual(blocked_unpaid.status_code, 409)
        self.assertEqual(blocked_unpaid.json()["code"], "EXITED_UNPAID_BLOCKED")

        override_ok = self.client.post(
            "/api/v1/gates/walk-in/entry",
            headers=self._auth_headers(op_token),
            json={
                "plate_number": "30F-888.99",
                "vehicle_type": "car",
                "override_unpaid": True,
                "override_reason": "Driver paid cash desk settlement",
            },
        )
        self.assertEqual(override_ok.status_code, 200)

        # Full lot (only slot A-01 occupied) -> walk-in denied (409 NO_AVAILABLE_SLOT)
        with self.SessionFactory() as db:
            with begin_immediate(db):
                slot_row = db.get(ParkingSlot, s_a1["id"])
                slot_row.status = "occupied"

        full_denied = self.client.post(
            "/api/v1/gates/walk-in/entry",
            headers=self._auth_headers(op_token),
            json={"plate_number": "51A-333.33", "vehicle_type": "car"},
        )
        self.assertEqual(full_denied.status_code, 409)
        self.assertEqual(full_denied.json()["code"], "NO_AVAILABLE_SLOT")


if __name__ == "__main__":
    unittest.main()
