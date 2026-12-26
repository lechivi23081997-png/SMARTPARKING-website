"""Phase 2 tests: Find My Car, save parked slot, enriched session history, locked VietQR & demo confirm -> exit barrier."""

from collections.abc import Generator
from datetime import datetime, timezone
import os
from pathlib import Path
import sys
import tempfile
import unittest
from urllib.parse import unquote

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import BACKEND_ROOT, get_settings
from app.core.database import begin_immediate, bootstrap_sqlite_wal, create_sqlite_engine, get_db
from app.main import app
from app.models.devices import Device, GateEvent, MqttOutbox
from app.models.operations import ParkingSession
from app.models.parking import ParkingSlot
from app.models.pricing import PricingConfig
from app.models.system import AuditLog
from app.schemas.billing import to_session_response

SCRIPTS_DIR = BACKEND_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from seed_demo import seed_demo_data  # noqa: E402


class Phase2UserExperienceTestCase(unittest.TestCase):
    """Verify Phase 2 backend features: Find Car, slot update, history enrichment, locked VietQR + auto exit barrier."""

    TEST_JWT_SECRET = "test-phase2-experience-ephemeral-signing-key-32b!"

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_phase2.db"
        self._saved_env = {
            key: os.environ.get(key)
            for key in (
                "SQLITE_DB_PATH",
                "JWT_SECRET_KEY",
                "ENVIRONMENT",
                "BANK_CODE",
                "BANK_ACCOUNT_NUMBER",
                "BANK_ACCOUNT_NAME",
            )
        }

        os.environ["SQLITE_DB_PATH"] = str(self.db_path)
        os.environ["JWT_SECRET_KEY"] = self.TEST_JWT_SECRET
        os.environ["ENVIRONMENT"] = "development"
        os.environ["BANK_CODE"] = "MB"
        os.environ["BANK_ACCOUNT_NUMBER"] = "0123456789"
        os.environ["BANK_ACCOUNT_NAME"] = "NGUYEN VAN A"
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

        seed_demo_data(session_factory=self.SessionFactory, demo_password="DemoPass@123")

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.engine.dispose()

        for key, prev_val in self._saved_env.items():
            if prev_val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev_val

        get_settings.cache_clear()
        self.tmpdir.cleanup()

    def _login(self, phone: str, password: str = "DemoPass@123") -> dict[str, str]:
        resp = self.client.post("/api/v1/auth/login", json={"phone": phone, "password": password})
        self.assertEqual(resp.status_code, 200, resp.text)
        return {"Authorization": f"Bearer {resp.json()['access_token']}"}

    def _entry_car_for_demo_user(self, op_hdr: dict[str, str], slot_code: str = "A01") -> int:
        with self.SessionFactory() as db:
            loop_in = db.scalar(select(Device).where(Device.device_code == "LOOP-IN-01"))
            slot = db.scalar(select(ParkingSlot).where(ParkingSlot.code == slot_code))
            assert loop_in is not None and slot is not None
            dev_id, slot_id = loop_in.id, slot.id

        r_in = self.client.post(
            "/api/v1/gates/events",
            headers=op_hdr,
            json={
                "device_id": dev_id,
                "device_event_id": f"P2-IN-{slot_code}",
                "lane_direction": "in",
                "event_type": "vehicle_passed_confirmed",
                "sensor_confirmed": 1,
                "detected_plate": "51A-123.45",
                "slot_id": slot_id,
            },
        )
        self.assertEqual(r_in.status_code, 200, r_in.text)
        sid = r_in.json()["session_id"]
        assert sid is not None
        return int(sid)

    def test_01_find_my_car_and_update_parked_slot_location(self) -> None:
        op_hdr = self._login("0900000002")
        user_hdr = self._login("0900000003")

        # 1. Before entering -> not found
        r_before = self.client.get("/api/v1/parking/find-car", headers=user_hdr)
        self.assertEqual(r_before.status_code, 200, r_before.text)
        self.assertFalse(r_before.json()["found"])
        self.assertEqual(r_before.json()["plate_number"], "51A-123.45")

        # 2. Car enters at A01 -> find-car returns A01 in CAR-A floor 1
        self._entry_car_for_demo_user(op_hdr, slot_code="A01")

        r_found = self.client.get("/api/v1/parking/find-car?plate=51A-123.45", headers=user_hdr)
        self.assertEqual(r_found.status_code, 200, r_found.text)
        body = r_found.json()
        self.assertTrue(body["found"])
        self.assertEqual(body["slot_code"], "A01")
        self.assertEqual(body["zone_code"], "CAR-A")
        self.assertEqual(body["floor"], "1")

        # 3. User updates their parked location to A04 (available car slot)
        with self.SessionFactory() as db:
            slot_a04 = db.scalar(select(ParkingSlot).where(ParkingSlot.code == "A04"))
            slot_b01 = db.scalar(select(ParkingSlot).where(ParkingSlot.code == "B01"))
            assert slot_a04 is not None and slot_b01 is not None
            a04_id, b01_id = slot_a04.id, slot_b01.id

        # Wrong vehicle type (motorbike slot B01 for a car) -> 422
        r_wrong_type = self.client.put(
            "/api/v1/parking/my-location",
            headers=user_hdr,
            json={"slot_id": b01_id},
        )
        self.assertEqual(r_wrong_type.status_code, 422, r_wrong_type.text)
        self.assertEqual(r_wrong_type.json()["code"], "SLOT_VEHICLE_TYPE_MISMATCH")

        # Valid move to A04 -> 200, A01 becomes available, A04 becomes occupied, audit recorded
        r_move = self.client.put(
            "/api/v1/parking/my-location",
            headers=user_hdr,
            json={"slot_id": a04_id},
        )
        self.assertEqual(r_move.status_code, 200, r_move.text)
        self.assertEqual(r_move.json()["slot_code"], "A04")

        with self.SessionFactory() as db:
            a01 = db.scalar(select(ParkingSlot).where(ParkingSlot.code == "A01"))
            a04 = db.scalar(select(ParkingSlot).where(ParkingSlot.code == "A04"))
            assert a01 is not None and a04 is not None
            self.assertEqual(a01.status, "available")
            self.assertEqual(a04.status, "occupied")
            audit_row = db.scalar(select(AuditLog).where(AuditLog.action == "USER_UPDATED_PARKED_SLOT"))
            self.assertIsNotNone(audit_row)

        # 4. Another user cannot query someone else's plate -> 403
        r_reg2 = self.client.post(
            "/api/v1/auth/register",
            json={"phone": "0988111222", "password": "UserPass@123", "full_name": "Other Driver"},
        )
        self.assertEqual(r_reg2.status_code, 201)
        other_hdr = {"Authorization": f"Bearer {r_reg2.json()['access_token']}"}
        r_forbid = self.client.get("/api/v1/parking/find-car?plate=51A-123.45", headers=other_hdr)
        self.assertEqual(r_forbid.status_code, 403)

    def test_02_session_history_enrichment_single_and_monthly_ticket_zero_fee(self) -> None:
        op_hdr = self._login("0900000002")
        user_hdr = self._login("0900000003")

        self._entry_car_for_demo_user(op_hdr, slot_code="A02")
        r_hist = self.client.get("/api/v1/sessions/me", headers=user_hdr)
        self.assertEqual(r_hist.status_code, 200, r_hist.text)
        rows = r_hist.json()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["slot_code"], "A02")
        self.assertEqual(row["zone_code"], "CAR-A")
        self.assertEqual(row["ticket_type"], "single")
        self.assertIsNotNone(row["duration_minutes"])
        self.assertEqual(row["total_fee_vnd"], row["estimated_fee_vnd"])

        # Verify monthly-ticket helper shows ticket_type="monthly" and total_fee_vnd=0
        with self.SessionFactory() as db:
            sess = db.scalar(select(ParkingSession))
            assert sess is not None
            sess.snapshot_pricing_name = "Vé tháng Ô tô cư dân"
            sess.snapshot_base_fee_vnd = 0
            sess.snapshot_extra_unit_fee_vnd = 0
            monthly_resp = to_session_response(sess, now=datetime.now(timezone.utc))
            self.assertEqual(monthly_resp.ticket_type, "monthly")
            self.assertEqual(monthly_resp.total_fee_vnd, 0)

    def test_03_locked_vietqr_amount_memo_and_demo_confirm_triggers_exit_barrier(self) -> None:
        op_hdr = self._login("0900000002")
        user_hdr = self._login("0900000003")

        session_id = self._entry_car_for_demo_user(op_hdr, slot_code="A03")

        # 1. Create VietQR payment -> verify locked amount AND transfer description with payment + session + plate
        r_pay = self.client.post(
            f"/api/v1/sessions/{session_id}/payments",
            headers=user_hdr,
            json={"method": "qr_bank"},
        )
        self.assertEqual(r_pay.status_code, 201, r_pay.text)
        pay = r_pay.json()
        self.assertTrue(pay["amount_locked"])
        self.assertTrue(pay["payment_code"].startswith("SPAY"))
        expected_memo = f"SP{int(session_id):04d} 51A12345"
        self.assertEqual(pay["transfer_content"], expected_memo)
        self.assertEqual(pay["transfer_description"], expected_memo)
        self.assertIsNotNone(pay["session_code"])

        decoded_qr = unquote(pay["qr_image_url"])
        self.assertIn("acc=0123456789", decoded_qr)
        self.assertIn("bank=MB", decoded_qr)
        self.assertIn(f"amount={pay['amount_vnd']}", decoded_qr)
        self.assertIn(f"des={expected_memo}", decoded_qr)

        # 2. Local confirm-demo blocked in production (403)
        os.environ["ENVIRONMENT"] = "production"
        get_settings.cache_clear()
        r_prod = self.client.post(f"/api/v1/payments/{pay['id']}/confirm-demo", headers=user_hdr)
        self.assertEqual(r_prod.status_code, 403, r_prod.text)
        self.assertEqual(r_prod.json()["code"], "MOCK_WEBHOOK_FORBIDDEN")

        # 3. Local confirm-demo in development settles payment and triggers exit barrier in mqtt_outbox
        os.environ["ENVIRONMENT"] = "development"
        get_settings.cache_clear()
        r_confirm = self.client.post(f"/api/v1/payments/{pay['id']}/confirm-demo", headers=user_hdr)
        self.assertEqual(r_confirm.status_code, 200, r_confirm.text)
        confirm = r_confirm.json()
        self.assertEqual(confirm["payment"]["status"], "paid")
        self.assertEqual(confirm["session_status"], "paid_waiting_exit")
        self.assertTrue(confirm["barrier_command_enqueued"])
        self.assertIsNotNone(confirm["barrier_command_id"])

        with self.SessionFactory() as db:
            cmd = db.scalar(select(MqttOutbox).where(MqttOutbox.command_id == confirm["barrier_command_id"]))
            self.assertIsNotNone(cmd)
            assert cmd is not None
            self.assertEqual(cmd.status, "pending")
            self.assertIn("GATE-OUT-BARRIER", cmd.topic)

            open_ev = db.scalar(
                select(GateEvent).where(
                    GateEvent.session_id == session_id,
                    GateEvent.event_type == "barrier_open_commanded",
                )
            )
            self.assertIsNotNone(open_ev)

            # Slot A03 remains occupied until exit sensor confirms vehicle actually left
            a03 = db.scalar(select(ParkingSlot).where(ParkingSlot.code == "A03"))
            assert a03 is not None
            self.assertEqual(a03.status, "occupied")


if __name__ == "__main__":
    unittest.main()
