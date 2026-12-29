"""Integration tests for Practical 4-Screen Architecture & 5s Real-Time Sync."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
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

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import BACKEND_ROOT, get_settings  # noqa: E402
from app.core.database import begin_immediate, bootstrap_sqlite_wal, create_sqlite_engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.billing import Payment  # noqa: E402
from app.models.devices import Device  # noqa: E402
from app.models.operations import ParkingSession  # noqa: E402
from app.models.parking import ParkingSlot  # noqa: E402
from app.models.system import AuditLog  # noqa: E402
from app.models.vehicles import Vehicle  # noqa: E402
from app.services.gate_kiosk_state import gate_kiosk_state  # noqa: E402

SCRIPTS_DIR = BACKEND_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from seed_demo import seed_demo_data  # noqa: E402


class Practical4ScreenTests(unittest.TestCase):
    """Covers booking-slot sync, SP<STT> <BIEN_SO>, smart exit evaluation, monitor snapshot, and public kiosk."""

    TEST_SEPAY_KEY = "test-sepay-key-4screen"

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "practical4.db"
        self.prev_env = {
            k: os.environ.get(k)
            for k in (
                "SQLITE_DB_PATH",
                "JWT_SECRET_KEY",
                "ENVIRONMENT",
                "SEPAY_API_KEY",
                "BANK_CODE",
                "BANK_ACCOUNT_NUMBER",
                "BANK_ACCOUNT_NAME",
                "ENABLE_BACKGROUND_WORKERS",
            )
        }
        os.environ["SQLITE_DB_PATH"] = str(self.db_path)
        os.environ["JWT_SECRET_KEY"] = "practical-4screen-secret-32-chars!"
        os.environ["ENVIRONMENT"] = "development"
        os.environ["SEPAY_API_KEY"] = self.TEST_SEPAY_KEY
        os.environ["BANK_CODE"] = "MB"
        os.environ["BANK_ACCOUNT_NUMBER"] = "0123456789"
        os.environ["BANK_ACCOUNT_NAME"] = "NGUYEN VAN A"
        os.environ["ENABLE_BACKGROUND_WORKERS"] = "false"
        get_settings.cache_clear()

        alembic_cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
        command.upgrade(alembic_cfg, "head")

        gate_kiosk_state.reset_kiosk_state()
        self.engine = create_sqlite_engine(f"sqlite+pysqlite:///{self.db_path.as_posix()}")
        bootstrap_sqlite_wal(self.engine)
        self.SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        self.addCleanup(self._cleanup_resources)

        def override_get_db() -> Generator[Session, None, None]:
            db = self.SessionFactory()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)

        seed_demo_data(session_factory=self.SessionFactory, demo_password="DemoPass@123")
        with self.SessionFactory() as db:
            self.veh_id = db.scalar(select(Vehicle.id).where(Vehicle.plate_number == "51A-123.45"))
            self.slot_a01_id = db.scalar(select(ParkingSlot.id).where(ParkingSlot.code == "A01"))
            self.slot_a02_id = db.scalar(select(ParkingSlot.id).where(ParkingSlot.code == "A02"))
            self.sens_in_id = db.scalar(select(Device.id).where(Device.device_code == "LOOP-IN-01"))
            self.sens_out_id = db.scalar(select(Device.id).where(Device.device_code == "LOOP-OUT-01"))
            assert all(x is not None for x in (self.veh_id, self.slot_a01_id, self.slot_a02_id, self.sens_in_id, self.sens_out_id))

    def _cleanup_resources(self) -> None:
        gate_kiosk_state.reset_kiosk_state()
        app.dependency_overrides.clear()
        self.engine.dispose()
        for k, v in self.prev_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_settings.cache_clear()
        self.tmpdir.cleanup()

    def tearDown(self) -> None:
        pass

    def _headers(self, phone: str, password: str = "DemoPass@123") -> dict[str, str]:
        resp = self.client.post("/api/v1/auth/login", json={"phone": phone, "password": password})
        self.assertEqual(resp.status_code, 200, resp.text)
        return {"Authorization": f"Bearer {resp.json()['access_token']}"}

    def test_01_booking_reserves_slot_and_cancel_restores_available(self) -> None:
        user_hdr = self._headers("0900000003")
        start = (datetime.now(timezone.utc) + timedelta(minutes=30)).replace(microsecond=0)
        end = start + timedelta(hours=2)

        r_bk = self.client.post(
            "/api/v1/bookings",
            headers=user_hdr,
            json={
                "vehicle_id": self.veh_id,
                "slot_id": self.slot_a02_id,
                "reserved_start_at": start.isoformat(),
                "reserved_end_at": end.isoformat(),
            },
        )
        self.assertEqual(r_bk.status_code, 201, r_bk.text)
        bk_id = r_bk.json()["id"]

        with self.SessionFactory() as db:
            slot = db.get(ParkingSlot, self.slot_a02_id)
            self.assertEqual(slot.status, "reserved")

        r_cancel = self.client.post(f"/api/v1/bookings/{bk_id}/cancel", headers=user_hdr, json={"reason": "Đổi lịch"})
        self.assertEqual(r_cancel.status_code, 200, r_cancel.text)

        with self.SessionFactory() as db:
            slot = db.get(ParkingSlot, self.slot_a02_id)
            self.assertEqual(slot.status, "available")

    def test_02_booked_vehicle_entry_uses_exact_slot_and_transitions_reserved_to_occupied(self) -> None:
        user_hdr = self._headers("0900000003")
        op_hdr = self._headers("0900000002")
        start = (datetime.now(timezone.utc) + timedelta(minutes=10)).replace(microsecond=0)
        end = start + timedelta(hours=2)

        # Book specifically A02 (not A01)
        r_bk = self.client.post(
            "/api/v1/bookings",
            headers=user_hdr,
            json={
                "vehicle_id": self.veh_id,
                "slot_id": self.slot_a02_id,
                "reserved_start_at": start.isoformat(),
                "reserved_end_at": end.isoformat(),
            },
        )
        self.assertEqual(r_bk.status_code, 201, r_bk.text)
        bk_id = r_bk.json()["id"]

        # Gate decision picks A02 and returns booking_id
        r_dec = self.client.post(
            "/api/v1/gates/walk-in/entry",
            headers=op_hdr,
            json={"plate_number": "51A-123.45", "vehicle_type": "car", "operator_verified": True},
        )
        self.assertEqual(r_dec.status_code, 200, r_dec.text)
        self.assertEqual(r_dec.json()["allocated_slot_code"], "A02")
        self.assertEqual(r_dec.json()["booking_id"], bk_id)

        # Gate sensor passage matches A02 automatically and marks checked_in + occupied
        r_ev = self.client.post(
            "/api/v1/gates/events",
            headers=op_hdr,
            json={
                "device_id": self.sens_in_id,
                "device_event_id": "BOOK-IN-1",
                "lane_direction": "in",
                "event_type": "vehicle_passed_confirmed",
                "sensor_confirmed": 1,
                "detected_plate": "51A-123.45",
            },
        )
        self.assertEqual(r_ev.status_code, 200, r_ev.text)
        sess_id = r_ev.json()["session_id"]

        with self.SessionFactory() as db:
            sess = db.get(ParkingSession, sess_id)
            self.assertEqual(sess.slot_id, self.slot_a02_id)
            self.assertEqual(sess.booking_id, bk_id)
            slot_a02 = db.get(ParkingSlot, self.slot_a02_id)
            self.assertEqual(slot_a02.status, "occupied")
            slot_a01 = db.get(ParkingSlot, self.slot_a01_id)
            self.assertEqual(slot_a01.status, "available")

    def test_03_vietqr_sp_stt_plate_format_and_sepay_webhook_both_formats(self) -> None:
        op_hdr = self._headers("0900000002")
        user_hdr = self._headers("0900000003")

        r_in = self.client.post(
            "/api/v1/gates/events",
            headers=op_hdr,
            json={
                "device_id": self.sens_in_id,
                "device_event_id": "PASS-MEMO-1",
                "lane_direction": "in",
                "event_type": "vehicle_passed_confirmed",
                "sensor_confirmed": 1,
                "detected_plate": "51A-123.45",
            },
        )
        self.assertEqual(r_in.status_code, 200, r_in.text)
        session_id = r_in.json()["session_id"]

        r_pay = self.client.post(
            f"/api/v1/sessions/{session_id}/payments",
            headers=user_hdr,
            json={"method": "qr_bank"},
        )
        self.assertEqual(r_pay.status_code, 201, r_pay.text)
        pay = r_pay.json()
        expected_memo = f"SP{session_id:04d} 51A12345"
        self.assertEqual(pay["transfer_content"], expected_memo)
        self.assertIn(f"des={expected_memo}", unquote(pay["qr_image_url"]))

        # SePay webhook containing ONLY new SP0001 51A12345 format (no SPAY code) settles accurately!
        r_hook = self.client.post(
            "/api/v1/payments/webhook/sepay",
            headers={"Authorization": f"Apikey {self.TEST_SEPAY_KEY}"},
            json={
                "id": 88001,
                "gateway": "MBBank",
                "accountNumber": "0123456789",
                "transferType": "in",
                "transferAmount": pay["amount_vnd"],
                "content": f"MBVCB.9999.{expected_memo}.CT",
            },
        )
        self.assertEqual(r_hook.status_code, 201, r_hook.text)
        hook_data = r_hook.json()
        self.assertEqual(hook_data["payment_code"], pay["payment_code"])
        self.assertEqual(hook_data["payment_status"], "paid")
        self.assertEqual(hook_data["session_status"], "paid_waiting_exit")

    def test_04_exit_evaluate_face_mismatch_denies_and_sets_kiosk_warning(self) -> None:
        op_hdr = self._headers("0900000002")
        self.client.post(
            "/api/v1/gates/events",
            headers=op_hdr,
            json={
                "device_id": self.sens_in_id,
                "device_event_id": "PASS-FACEWARN-1",
                "lane_direction": "in",
                "event_type": "vehicle_passed_confirmed",
                "sensor_confirmed": 1,
                "detected_plate": "51A-123.45",
            },
        )

        r_eval = self.client.post(
            "/api/v1/gates/exit/evaluate",
            headers=op_hdr,
            json={"plate_number": "51A12345", "face_verified": False, "face_confidence": 0.32},
        )
        self.assertEqual(r_eval.status_code, 200, r_eval.text)
        data = r_eval.json()
        self.assertEqual(data["decision"], "DENY_FACE_MISMATCH")
        self.assertFalse(data["barrier_opened"])
        self.assertEqual(data["kiosk_status"], "face_warning")

        r_kiosk = self.client.get("/api/v1/public/gate-kiosk")
        self.assertEqual(r_kiosk.status_code, 200)
        self.assertEqual(r_kiosk.json()["status"], "face_warning")

    def test_05_exit_evaluate_unpaid_requires_qr_then_webhook_flips_kiosk_paid_open(self) -> None:
        op_hdr = self._headers("0900000002")
        self.client.post(
            "/api/v1/gates/events",
            headers=op_hdr,
            json={
                "device_id": self.sens_in_id,
                "device_event_id": "PASS-UNPAID-1",
                "lane_direction": "in",
                "event_type": "vehicle_passed_confirmed",
                "sensor_confirmed": 1,
                "detected_plate": "51A-123.45",
            },
        )

        r_eval = self.client.post(
            "/api/v1/gates/exit/evaluate",
            headers=op_hdr,
            json={"plate_number": "51A12345", "face_verified": True, "face_confidence": 0.96},
        )
        self.assertEqual(r_eval.status_code, 200, r_eval.text)
        data = r_eval.json()
        self.assertEqual(data["decision"], "REQUIRE_PAYMENT")
        self.assertFalse(data["barrier_opened"])
        self.assertIsNotNone(data["payment"])
        memo = data["payment"]["transfer_content"]
        amount = data["payment"]["amount_vnd"]

        # Public kiosk shows waiting_payment with VietQR and transfer_content
        kiosk_wait = self.client.get("/api/v1/public/gate-kiosk").json()
        self.assertEqual(kiosk_wait["status"], "waiting_payment")
        self.assertEqual(kiosk_wait["transfer_content"], memo)

        # Bank transfer arrives -> kiosk flips automatically to paid_open!
        r_hook = self.client.post(
            "/api/v1/payments/webhook/sepay",
            headers={"Authorization": f"Apikey {self.TEST_SEPAY_KEY}"},
            json={
                "id": 88002,
                "gateway": "MBBank",
                "accountNumber": "0123456789",
                "transferType": "in",
                "transferAmount": amount,
                "content": f"CHUYEN KHOAN {memo}",
            },
        )
        self.assertEqual(r_hook.status_code, 201, r_hook.text)

        kiosk_open = self.client.get("/api/v1/public/gate-kiosk").json()
        self.assertEqual(kiosk_open["status"], "paid_open")

    def test_06_exit_evaluate_prepaid_within_15m_auto_opens_barrier(self) -> None:
        op_hdr = self._headers("0900000002")
        user_hdr = self._headers("0900000003")

        r_in = self.client.post(
            "/api/v1/gates/events",
            headers=op_hdr,
            json={
                "device_id": self.sens_in_id,
                "device_event_id": "PASS-PREPAID-1",
                "lane_direction": "in",
                "event_type": "vehicle_passed_confirmed",
                "sensor_confirmed": 1,
                "detected_plate": "51A-123.45",
            },
        )
        session_id = r_in.json()["session_id"]

        r_pay = self.client.post(
            f"/api/v1/sessions/{session_id}/payments",
            headers=user_hdr,
            json={"method": "qr_bank"},
        )
        pay_id = r_pay.json()["id"]
        r_confirm = self.client.post(f"/api/v1/payments/{pay_id}/confirm-demo", headers=user_hdr)
        self.assertEqual(r_confirm.status_code, 200, r_confirm.text)

        r_eval = self.client.post(
            "/api/v1/gates/exit/evaluate",
            headers=op_hdr,
            json={"plate_number": "51A12345", "face_verified": True, "face_confidence": 0.98},
        )
        self.assertEqual(r_eval.status_code, 200, r_eval.text)
        data = r_eval.json()
        self.assertEqual(data["decision"], "ALLOW_EXIT_PREPAID")
        self.assertTrue(data["prepaid_within_15m"])
        self.assertTrue(data["barrier_opened"])
        self.assertIsNotNone(data["barrier_command_id"])
        self.assertEqual(data["kiosk_status"], "paid_open")

    def test_07_exit_evaluate_prepaid_over_15m_extra_fee_and_manual_override_audit(self) -> None:
        op_hdr = self._headers("0900000002")
        user_hdr = self._headers("0900000003")

        r_in = self.client.post(
            "/api/v1/gates/events",
            headers=op_hdr,
            json={
                "device_id": self.sens_in_id,
                "device_event_id": "PASS-LATE-1",
                "lane_direction": "in",
                "event_type": "vehicle_passed_confirmed",
                "sensor_confirmed": 1,
                "detected_plate": "51A-123.45",
            },
        )
        session_id = r_in.json()["session_id"]

        r_pay = self.client.post(
            f"/api/v1/sessions/{session_id}/payments",
            headers=user_hdr,
            json={"method": "qr_bank"},
        )
        pay_id = r_pay.json()["id"]
        self.client.post(f"/api/v1/payments/{pay_id}/confirm-demo", headers=user_hdr)

        # Backdate check_in_at (95 mins ago) & paid_at (25 mins ago) so extra 30-min block fee accrues past 15m grace
        with self.SessionFactory() as db:
            with begin_immediate(db):
                sess = db.get(ParkingSession, session_id)
                pay = db.get(Payment, pay_id)
                now = datetime.now(timezone.utc).replace(microsecond=0)
                sess.check_in_at = now - timedelta(minutes=95)
                pay.paid_at = now - timedelta(minutes=25)

        r_eval = self.client.post(
            "/api/v1/gates/exit/evaluate",
            headers=op_hdr,
            json={
                "plate_number": "51A12345",
                "face_verified": False,
                "override_face": True,
                "override_reason": "Xác nhận chủ xe xuất trình giấy tờ hợp lệ",
            },
        )
        self.assertEqual(r_eval.status_code, 200, r_eval.text)
        data = r_eval.json()
        self.assertEqual(data["decision"], "REQUIRE_PAYMENT")
        self.assertFalse(data["prepaid_within_15m"])
        self.assertGreater(data["remaining_vnd"], 0)
        self.assertIsNotNone(data["payment"])

        with self.SessionFactory() as db:
            audit_row = db.scalar(
                select(AuditLog).where(
                    AuditLog.action == "OPERATOR_OVERRIDE_EXIT_FACE",
                    AuditLog.entity_id == str(session_id),
                )
            )
            self.assertIsNotNone(audit_row)

    def test_08_monitor_snapshot_rbac_and_public_kiosk_no_pii_and_exit_resets_idle(self) -> None:
        user_hdr = self._headers("0900000003")
        op_hdr = self._headers("0900000002")

        self.assertEqual(self.client.get("/api/v1/gates/monitor-snapshot", headers=user_hdr).status_code, 403)

        r_wk = self.client.post(
            "/api/v1/gates/walk-in/entry",
            headers=op_hdr,
            json={"plate_number": "51G99988", "vehicle_type": "car", "operator_verified": True},
        )
        self.assertEqual(r_wk.status_code, 200, r_wk.text)
        r_in2 = self.client.post(
            "/api/v1/gates/events",
            headers=op_hdr,
            json={
                "device_id": self.sens_in_id,
                "device_event_id": "PASS-MON-2",
                "lane_direction": "in",
                "event_type": "vehicle_passed_confirmed",
                "sensor_confirmed": 1,
                "detected_plate": "51G99988",
            },
        )
        self.assertEqual(r_in2.status_code, 200, r_in2.text)
        sess_id = r_in2.json()["session_id"]

        r_snap = self.client.get("/api/v1/gates/monitor-snapshot", headers=op_hdr)
        self.assertEqual(r_snap.status_code, 200, r_snap.text)
        snap = r_snap.json()
        self.assertEqual(len(snap["slots"]), 16)
        self.assertEqual(len(snap["open_sessions"]), 1)
        self.assertEqual(snap["latest_entry"]["plate_number"], "51G99988")

        r_eval = self.client.post(
            "/api/v1/gates/exit/evaluate",
            headers=op_hdr,
            json={"plate_number": "51G99988", "face_verified": True},
        )
        amount = r_eval.json()["payment"]["amount_vnd"]
        memo = r_eval.json()["payment"]["transfer_content"]
        self.client.post(
            "/api/v1/payments/webhook/sepay",
            headers={"Authorization": f"Apikey {self.TEST_SEPAY_KEY}"},
            json={
                "id": 88003,
                "gateway": "MBBank",
                "accountNumber": "0123456789",
                "transferType": "in",
                "transferAmount": amount,
                "content": memo,
            },
        )

        r_kiosk = self.client.get("/api/v1/public/gate-kiosk")
        kiosk_body = r_kiosk.text
        self.assertNotIn("0900000003", kiosk_body)
        self.assertNotIn("Khách hàng", kiosk_body)
        self.assertEqual(r_kiosk.json()["status"], "paid_open")

        r_out = self.client.post(
            "/api/v1/gates/events",
            headers=op_hdr,
            json={
                "device_id": self.sens_out_id,
                "device_event_id": "EXIT-MON-1",
                "lane_direction": "out",
                "event_type": "vehicle_passed_confirmed",
                "sensor_confirmed": 1,
                "session_id": sess_id,
            },
        )
        self.assertEqual(r_out.status_code, 200, r_out.text)
        kiosk_after = self.client.get("/api/v1/public/gate-kiosk").json()
        self.assertEqual(kiosk_after["status"], "idle")


if __name__ == "__main__":
    unittest.main()
