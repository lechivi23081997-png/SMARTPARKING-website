"""Final Website Integration tests: VietQR MB Bank, SePay webhook + auto exit barrier, seed_demo idempotency, cameras."""

from collections.abc import Generator
import os
from pathlib import Path
import sys
import tempfile
import unittest

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import BACKEND_ROOT, get_settings
from app.core.database import bootstrap_sqlite_wal, create_sqlite_engine, get_db
from app.main import app
from app.models.accounts import Account
from app.models.devices import Camera, Device, GateEvent, MqttOutbox
from app.models.parking import ParkingSlot, ParkingZone
from app.models.pricing import PricingConfig
from app.models.system import AuditLog
from app.models.vehicles import Vehicle
from app.services.gate_kiosk_state import gate_kiosk_state

SCRIPTS_DIR = BACKEND_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from seed_demo import seed_demo_data  # noqa: E402


class FinalWebsiteIntegrationTestCase(unittest.TestCase):
    """Verify SePay + MB Bank VietQR payment flow, auto exit barrier outbox, cameras API, and demo seed."""

    TEST_JWT_SECRET = "test-final-integration-ephemeral-signing-key-32b!"
    TEST_SEPAY_KEY = "sepay-live-test-apikey-987654321"

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_final_integration.db"
        self._saved_env = {
            key: os.environ.get(key)
            for key in (
                "SQLITE_DB_PATH",
                "JWT_SECRET_KEY",
                "ENVIRONMENT",
                "BANK_CODE",
                "BANK_ACCOUNT_NUMBER",
                "BANK_ACCOUNT_NAME",
                "SEPAY_API_KEY",
                "PAYMENT_WEBHOOK_SECRET",
            )
        }

        os.environ["SQLITE_DB_PATH"] = str(self.db_path)
        os.environ["JWT_SECRET_KEY"] = self.TEST_JWT_SECRET
        os.environ["ENVIRONMENT"] = "development"
        os.environ["BANK_CODE"] = "MB"
        os.environ["BANK_ACCOUNT_NUMBER"] = "0987654321"
        os.environ["BANK_ACCOUNT_NAME"] = "NGUYEN VAN A"
        os.environ["SEPAY_API_KEY"] = self.TEST_SEPAY_KEY
        os.environ["PAYMENT_WEBHOOK_SECRET"] = "generic-secret-xyz"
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

    def test_01_seed_demo_is_strictly_idempotent(self) -> None:
        first = seed_demo_data(session_factory=self.SessionFactory, demo_password="DemoPass@123")
        self.assertEqual(first["accounts"], 3)
        self.assertEqual(first["vehicles"], 1)
        self.assertEqual(first["zones"], 2)
        self.assertEqual(first["slots"], 16)
        self.assertEqual(first["pricing"], 2)
        self.assertEqual(first["devices"], 6)
        self.assertEqual(first["cameras"], 2)

        # Second run must create zero new rows.
        second = seed_demo_data(session_factory=self.SessionFactory, demo_password="DemoPass@123")
        self.assertTrue(all(v == 0 for v in second.values()), second)

        with self.SessionFactory() as db:
            self.assertEqual(db.scalar(select(func.count(Account.id))), 3)
            self.assertEqual(db.scalar(select(func.count(Vehicle.id))), 1)
            self.assertEqual(db.scalar(select(func.count(ParkingZone.id))), 2)
            self.assertEqual(db.scalar(select(func.count(ParkingSlot.id))), 16)
            self.assertEqual(db.scalar(select(func.count(PricingConfig.id))), 2)
            self.assertEqual(db.scalar(select(func.count(Device.id))), 6)
            self.assertEqual(db.scalar(select(func.count(Camera.id))), 2)

        # Admin can list the 2 seeded cameras via GET /api/v1/admin/cameras
        admin_hdr = self._login("0900000001")
        cams_resp = self.client.get("/api/v1/admin/cameras", headers=admin_hdr)
        self.assertEqual(cams_resp.status_code, 200, cams_resp.text)
        self.assertEqual(len(cams_resp.json()), 2)

        # Operator can read gate devices & open sessions without Admin role
        op_hdr = self._login("0900000002")
        op_dev_resp = self.client.get("/api/v1/gates/devices", headers=op_hdr)
        self.assertEqual(op_dev_resp.status_code, 200, op_dev_resp.text)
        self.assertEqual(len(op_dev_resp.json()), 6)
        op_sess_resp = self.client.get("/api/v1/gates/sessions?status=open", headers=op_hdr)
        self.assertEqual(op_sess_resp.status_code, 200, op_sess_resp.text)
        self.assertEqual(op_sess_resp.json(), [])

    def test_02_vietqr_generation_sepay_webhook_and_auto_exit_barrier(self) -> None:
        seed_demo_data(session_factory=self.SessionFactory, demo_password="DemoPass@123")
        op_hdr = self._login("0900000002")
        user_hdr = self._login("0900000003")

        # 1. Sensor-confirmed entry for registered car 51A-123.45 -> creates active session & occupies slot
        with self.SessionFactory() as db:
            in_sensor = db.scalar(select(Device).where(Device.device_code == "LOOP-IN-01"))
            assert in_sensor is not None
            in_sensor_id = in_sensor.id

        ev_resp = self.client.post(
            "/api/v1/gates/events",
            headers=op_hdr,
            json={
                "device_id": in_sensor_id,
                "device_event_id": "ENTRY-SEPAY-TEST-01",
                "lane_direction": "in",
                "event_type": "vehicle_passed_confirmed",
                "sensor_confirmed": 1,
                "detected_plate": "51A-123.45",
            },
        )
        self.assertEqual(ev_resp.status_code, 200, ev_resp.text)
        session_id = ev_resp.json()["session_id"]
        self.assertIsNotNone(session_id)

        # 2. User creates VietQR bank-transfer payment
        pay_resp = self.client.post(
            f"/api/v1/sessions/{session_id}/payments",
            headers=user_hdr,
            json={"method": "qr_bank"},
        )
        self.assertEqual(pay_resp.status_code, 201, pay_resp.text)
        pay = pay_resp.json()
        payment_code = pay["payment_code"]
        amount_vnd = pay["amount_vnd"]

        # Alphanumeric code without hyphens + dynamic SePay VietQR image URL
        self.assertTrue(payment_code.startswith("SPAY"), payment_code)
        self.assertNotIn("-", payment_code)
        expected_memo = f"SP{int(session_id):04d} 51A12345"
        self.assertEqual(pay["transfer_content"], expected_memo)
        self.assertTrue(pay["qr_payload"].startswith("https://qr.sepay.vn/img?"), pay["qr_payload"])
        self.assertIn("acc=0987654321", pay["qr_payload"])
        self.assertIn("bank=MB", pay["qr_payload"])
        self.assertIn(f"amount={amount_vnd}", pay["qr_payload"])
        self.assertIn(f"des=SP{int(session_id):04d}%2051A12345", pay["qr_payload"])
        self.assertEqual(pay["qr_image_url"], pay["qr_payload"])
        self.assertEqual(pay["bank_code"], "MB")
        self.assertEqual(pay["bank_account_number"], "0987654321")
        self.assertEqual(pay["bank_account_name"], "NGUYEN VAN A")

        # 3. SePay webhook rejects missing/wrong Apikey with 401
        r_no_auth = self.client.post(
            "/api/v1/payments/webhook/sepay",
            json={
                "id": 90001,
                "gateway": "MBBank",
                "transferType": "in",
                "transferAmount": amount_vnd,
                "content": f"MBVCB.12345.{payment_code}.CT",
            },
        )
        self.assertEqual(r_no_auth.status_code, 401)

        r_bad_auth = self.client.post(
            "/api/v1/payments/webhook/sepay",
            headers={"Authorization": "Apikey wrong-key"},
            json={
                "id": 90001,
                "gateway": "MBBank",
                "transferType": "in",
                "transferAmount": amount_vnd,
                "content": f"MBVCB.12345.{payment_code}.CT",
            },
        )
        self.assertEqual(r_bad_auth.status_code, 401)

        # 4. Outgoing transfer (transferType="out") is cleanly ignored with HTTP 201 + success=true
        r_out = self.client.post(
            "/api/v1/payments/webhook/sepay",
            headers={"Authorization": f"Apikey {self.TEST_SEPAY_KEY}"},
            json={
                "id": 90002,
                "gateway": "MBBank",
                "transferType": "out",
                "transferAmount": amount_vnd,
                "content": f"Transfer out {payment_code}",
            },
        )
        self.assertEqual(r_out.status_code, 201, r_out.text)
        self.assertTrue(r_out.json()["success"])
        self.assertTrue(r_out.json()["ignored"])

        # 5. Simulate vehicle arriving at exit gate Kiosk (waiting_payment), then valid incoming SePay transfer
        # extracts SPAY code from content, settles payment, transitions session to paid_waiting_exit,
        # and auto-enqueues exit barrier command!
        gate_kiosk_state.set_waiting_payment(
            session_id=session_id,
            plate_number="51A-123.45",
            check_in_at=None,
            check_out_at=None,
            amount_vnd=amount_vnd,
            payment_id=pay["id"],
            payment_code=payment_code,
            transfer_content=expected_memo,
            qr_image_url=pay["qr_image_url"],
            qr_payload=pay["qr_payload"],
            bank_code="MB",
            bank_account_number="0987654321",
            bank_account_name="NGUYEN VAN A",
        )
        r_ok = self.client.post(
            "/api/v1/payments/webhook/sepay",
            headers={"Authorization": f"Apikey {self.TEST_SEPAY_KEY}"},
            json={
                "id": 90003,
                "gateway": "MBBank",
                "transactionDate": "2026-12-14 03:30:00",
                "accountNumber": "0987654321",
                "code": None,
                "content": f"MBVCB.888123.{payment_code}.CT TU NGUYEN VAN B",
                "transferType": "in",
                "transferAmount": amount_vnd,
                "referenceCode": "FT2634800001",
            },
        )
        self.assertEqual(r_ok.status_code, 201, r_ok.text)
        body = r_ok.json()
        self.assertTrue(body["success"])
        self.assertFalse(body["ignored"])
        self.assertFalse(body["idempotent_replay"])
        self.assertEqual(body["payment_code"], payment_code)
        self.assertEqual(body["payment_status"], "paid")
        self.assertEqual(body["session_status"], "paid_waiting_exit")
        self.assertTrue(body["barrier_command_enqueued"])

        # Verify exit barrier command in mqtt_outbox, gate_events, audit_logs, and slot STILL occupied!
        with self.SessionFactory() as db:
            outbox_rows = db.scalars(select(MqttOutbox)).all()
            self.assertEqual(len(outbox_rows), 1)
            self.assertEqual(outbox_rows[0].status, "pending")
            self.assertIn("GATE-OUT-BARRIER", outbox_rows[0].topic)

            open_ev = db.scalar(
                select(GateEvent).where(
                    GateEvent.session_id == session_id,
                    GateEvent.event_type == "barrier_open_commanded",
                )
            )
            self.assertIsNotNone(open_ev)
            assert open_ev is not None
            self.assertEqual(open_ev.sensor_confirmed, 0)
            self.assertEqual(open_ev.lane_direction, "out")

            audit_row = db.scalar(
                select(AuditLog).where(AuditLog.action == "EXIT_BARRIER_AUTO_COMMANDED")
            )
            self.assertIsNotNone(audit_row)

            # Slot MUST remain occupied until exit sensor confirms vehicle passed!
            occupied_slots = db.scalars(
                select(ParkingSlot).where(ParkingSlot.status == "occupied")
            ).all()
            self.assertEqual(len(occupied_slots), 1)

        # 6. Duplicate SePay webhook id replays idempotently without enqueuing another barrier command
        r_dup = self.client.post(
            "/api/v1/payments/webhook/sepay",
            headers={"Authorization": f"Apikey {self.TEST_SEPAY_KEY}"},
            json={
                "id": 90003,
                "gateway": "MBBank",
                "accountNumber": "0987654321",
                "transferType": "in",
                "transferAmount": amount_vnd,
                "content": f"MBVCB.888123.{payment_code}.CT TU NGUYEN VAN B",
            },
        )
        gate_kiosk_state.reset_kiosk_state()
        self.assertEqual(r_dup.status_code, 201, r_dup.text)
        self.assertTrue(r_dup.json()["success"])
        self.assertTrue(r_dup.json()["idempotent_replay"])
        with self.SessionFactory() as db:
            self.assertEqual(db.scalar(select(func.count(MqttOutbox.id))), 1)

    def test_03_sepay_webhook_returns_403_when_api_key_not_configured(self) -> None:
        os.environ["SEPAY_API_KEY"] = ""
        get_settings.cache_clear()

        resp = self.client.post(
            "/api/v1/payments/webhook/sepay",
            headers={"Authorization": "Apikey anything"},
            json={
                "id": 90099,
                "transferType": "in",
                "transferAmount": 20000,
                "content": "SPAY12345678",
            },
        )
        self.assertEqual(resp.status_code, 403)


if __name__ == "__main__":
    unittest.main()
