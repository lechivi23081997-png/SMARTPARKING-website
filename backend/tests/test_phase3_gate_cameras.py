"""Phase 3 tests: 4-camera Way A entry/exit verification, monthly auto-exit, single QR, plate fix, and incidents."""

import base64
from collections.abc import Generator
import os
from pathlib import Path
import sys
import tempfile
import unittest

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import BACKEND_ROOT, get_settings
from app.core.database import begin_immediate, bootstrap_sqlite_wal, create_sqlite_engine, get_db
from app.core.storage import DEFAULT_STORAGE_ROOT
from app.main import app
from app.models.devices import Device, MqttOutbox
from app.models.parking import ParkingSlot
from app.models.pricing import PricingConfig
from app.models.system import AuditLog, Notification

SCRIPTS_DIR = BACKEND_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from seed_demo import seed_demo_data  # noqa: E402

# Minimal valid 1x1 PNG (bytes) for camera snapshot tests
TINY_PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)
TINY_PNG_DATA_URL = "data:image/png;base64," + base64.b64encode(TINY_PNG_BYTES).decode("ascii")


class Phase3GateCamerasTestCase(unittest.TestCase):
    """Verify Phase 3 4-camera Way A entry/exit recognition, plate correction, manual close, and incidents."""

    TEST_JWT_SECRET = "test-phase3-cameras-ephemeral-signing-key-32b!"

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_phase3.db"
        self.created_snapshot_files: list[Path] = []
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

        for path in self.created_snapshot_files:
            path.unlink(missing_ok=True)

        for key, prev_val in self._saved_env.items():
            if prev_val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev_val

        get_settings.cache_clear()
        self.tmpdir.cleanup()

    def _track_snapshot_url(self, url: str | None) -> None:
        if url and url.startswith("/api/v1/gates/snapshots/"):
            fname = url.split("?", 1)[0].rsplit("/", 1)[-1]
            self.created_snapshot_files.append(DEFAULT_STORAGE_ROOT / "gates" / fname)

    def _login(self, phone: str, password: str = "DemoPass@123") -> dict[str, str]:
        resp = self.client.post("/api/v1/auth/login", json={"phone": phone, "password": password})
        self.assertEqual(resp.status_code, 200, resp.text)
        return {"Authorization": f"Bearer {resp.json()['access_token']}"}

    def test_01_2cam_entry_single_ticket_exit_qr_and_snapshot_serving(self) -> None:
        user_hdr = self._login("0900000003")
        op_hdr = self._login("0900000002")

        # User grants consent and registers face sample
        r_con = self.client.post(
            "/api/v1/biometrics/consent/grant",
            headers=user_hdr,
            json={"consent_version": "v1", "purpose": "Xac thuc khuon mat cong vao ra"},
        )
        self.assertEqual(r_con.status_code, 201, r_con.text)
        r_face = self.client.post(
            "/api/v1/biometrics/upload-face",
            headers=user_hdr,
            json={"face_image_base64": TINY_PNG_DATA_URL, "capture_source": "webcam"},
        )
        self.assertEqual(r_face.status_code, 201, r_face.text)
        face_body = r_face.json()
        for rel_p in (face_body.get("embedding_file_path"), face_body.get("sample_image_path")):
            if rel_p:
                self.created_snapshot_files.append(DEFAULT_STORAGE_ROOT / rel_p)

        # Operator triggers Cam 1 (Entry Face) + Cam 2 (Entry Plate)
        r_in = self.client.post(
            "/api/v1/gates/verify-entry",
            headers=op_hdr,
            json={
                "plate_number": "51A-123.45",
                "vehicle_type": "car",
                "entry_face_image_base64": TINY_PNG_DATA_URL,
                "entry_plate_image_base64": TINY_PNG_DATA_URL,
                "source_mode": "webcam",
                "auto_open_barrier": True,
            },
        )
        self.assertEqual(r_in.status_code, 201, r_in.text)
        in_data = r_in.json()
        self.assertTrue(in_data["allowed"])
        self.assertEqual(in_data["plate_number"], "51A-123.45")
        self.assertEqual(in_data["face_match_status"], "matched")
        self.assertGreaterEqual(in_data["face_confidence"], 0.9)
        self.assertEqual(in_data["ticket_type"], "single")
        self.assertTrue(in_data["barrier_command_enqueued"])
        self.assertIsNotNone(in_data["entry_face_url"])
        self.assertIsNotNone(in_data["entry_plate_url"])
        self._track_snapshot_url(in_data["entry_face_url"])
        self._track_snapshot_url(in_data["entry_plate_url"])

        # Snapshot endpoint serves saved image and blocks path traversal
        r_img = self.client.get(in_data["entry_face_url"])
        self.assertEqual(r_img.status_code, 200)
        self.assertEqual(r_img.content, TINY_PNG_BYTES)
        r_bad = self.client.get("/api/v1/gates/snapshots/..%2Fsmart_parking.db")
        self.assertIn(r_bad.status_code, (400, 404))

        # Operator triggers Cam 3 (Exit Face) + Cam 4 (Exit Plate) -> unpaid single ticket shows locked QR
        r_out = self.client.post(
            "/api/v1/gates/verify-exit",
            headers=op_hdr,
            json={
                "session_id": in_data["session_id"],
                "plate_number": "51A-123.45",
                "exit_face_image_base64": TINY_PNG_DATA_URL,
                "exit_plate_image_base64": TINY_PNG_DATA_URL,
                "source_mode": "upload",
                "confirm_exit_now": False,
            },
        )
        self.assertEqual(r_out.status_code, 200, r_out.text)
        out_data = r_out.json()
        self._track_snapshot_url(out_data["exit_face_url"])
        self._track_snapshot_url(out_data["exit_plate_url"])
        self.assertTrue(out_data["plate_matched"])
        self.assertTrue(out_data["face_matched"])
        self.assertEqual(out_data["entry_face_url"].split("?", 1)[0], in_data["entry_face_url"].split("?", 1)[0])
        self.assertEqual(out_data["entry_plate_url"].split("?", 1)[0], in_data["entry_plate_url"].split("?", 1)[0])
        self.assertIsNotNone(out_data["exit_face_url"])
        self.assertIsNotNone(out_data["exit_plate_url"])
        self.assertTrue(out_data["payment_required"])
        self.assertFalse(out_data["auto_barrier_opened"])
        self.assertGreater(out_data["remaining_vnd"], 0)
        self.assertIsNotNone(out_data["payment_code"])
        self.assertIn("51A12345", out_data["transfer_description"])
        self.assertIn(f"amount={out_data['remaining_vnd']}", out_data["qr_image_url"])

        # Bank webhook confirms exact single-ticket QR payment -> triggers exit barrier outbox
        r_wh = self.client.post(
            "/api/v1/payments/webhook/mock_payment",
            json={
                "provider_tx_id": "P3-TX-001",
                "idempotency_key": "P3-IDEMP-001",
                "payment_code": out_data["payment_code"],
                "amount_vnd": out_data["remaining_vnd"],
                "status": "success",
            },
        )
        self.assertEqual(r_wh.status_code, 200, r_wh.text)
        self.assertEqual(r_wh.json()["session_status"], "paid_waiting_exit")
        self.assertTrue(r_wh.json()["barrier_command_enqueued"])

        # Operator confirms final exit -> completes session and frees slot
        r_done = self.client.post(
            "/api/v1/gates/verify-exit",
            headers=op_hdr,
            json={
                "session_id": in_data["session_id"],
                "plate_number": "51A-123.45",
                "source_mode": "simulator",
                "confirm_exit_now": True,
            },
        )
        self.assertEqual(r_done.status_code, 200, r_done.text)
        done_data = r_done.json()
        self.assertEqual(done_data["session_status"], "completed")
        self.assertTrue(done_data["auto_barrier_opened"])
        self.assertEqual(done_data["remaining_vnd"], 0)

        with self.SessionFactory() as db:
            slot = db.get(ParkingSlot, in_data["slot_id"])
            assert slot is not None
            self.assertEqual(slot.status, "available")

    def test_02_2cam_exit_monthly_pass_auto_opens_barrier(self) -> None:
        op_hdr = self._login("0900000002")

        # Configure car pricing as active monthly pass (0 VND/visit)
        with self.SessionFactory() as db:
            with begin_immediate(db):
                cfg = db.scalar(select(PricingConfig).where(PricingConfig.vehicle_type == "car"))
                assert cfg is not None
                cfg.name = "Vé tháng Ô tô"
                cfg.base_fee_vnd = 0
                cfg.extra_unit_fee_vnd = 0

        r_in = self.client.post(
            "/api/v1/gates/verify-entry",
            headers=op_hdr,
            json={
                "plate_number": "51A-123.45",
                "vehicle_type": "car",
                "entry_face_image_base64": TINY_PNG_DATA_URL,
                "entry_plate_image_base64": TINY_PNG_DATA_URL,
                "source_mode": "simulator",
                "auto_open_barrier": True,
            },
        )
        self.assertEqual(r_in.status_code, 201, r_in.text)
        in_data = r_in.json()
        self._track_snapshot_url(in_data["entry_face_url"])
        self._track_snapshot_url(in_data["entry_plate_url"])
        self.assertEqual(in_data["ticket_type"], "monthly")

        # Exit with confirm_exit_now=False still auto-opens exit barrier because valid monthly pass!
        r_out = self.client.post(
            "/api/v1/gates/verify-exit",
            headers=op_hdr,
            json={
                "session_id": in_data["session_id"],
                "plate_number": "51A-123.45",
                "exit_face_image_base64": TINY_PNG_DATA_URL,
                "exit_plate_image_base64": TINY_PNG_DATA_URL,
                "source_mode": "webcam",
                "confirm_exit_now": False,
            },
        )
        self.assertEqual(r_out.status_code, 200, r_out.text)
        out_data = r_out.json()
        self._track_snapshot_url(out_data["exit_face_url"])
        self._track_snapshot_url(out_data["exit_plate_url"])
        self.assertEqual(out_data["ticket_type"], "monthly")
        self.assertEqual(out_data["total_fee_vnd"], 0)
        self.assertFalse(out_data["payment_required"])
        self.assertTrue(out_data["auto_barrier_opened"])
        self.assertIsNotNone(out_data["barrier_command_id"])
        self.assertEqual(out_data["session_status"], "completed")

        with self.SessionFactory() as db:
            slot = db.get(ParkingSlot, in_data["slot_id"])
            assert slot is not None
            self.assertEqual(slot.status, "available")
            outbox = db.scalar(select(MqttOutbox).where(MqttOutbox.command_id == out_data["barrier_command_id"]))
            self.assertIsNotNone(outbox)

    def test_03_manual_plate_correction_updates_session_and_logs_audit(self) -> None:
        op_hdr = self._login("0900000002")

        # Enter walk-in with misread plate
        r_in = self.client.post(
            "/api/v1/gates/verify-entry",
            headers=op_hdr,
            json={
                "plate_number": "30F-888.90",
                "vehicle_type": "car",
                "source_mode": "simulator",
                "auto_open_barrier": True,
            },
        )
        self.assertEqual(r_in.status_code, 201, r_in.text)
        sess_id = r_in.json()["session_id"]

        # Operator corrects plate at gate
        r_fix = self.client.post(
            "/api/v1/gates/correct-plate",
            headers=op_hdr,
            json={
                "lane_direction": "in",
                "old_plate_number": "30F-888.90",
                "corrected_plate_number": "30F-888.99",
                "session_id": sess_id,
                "reason": "AI doc nham so 9 thanh so 0 do choi den",
            },
        )
        self.assertEqual(r_fix.status_code, 200, r_fix.text)
        fix_data = r_fix.json()
        self.assertEqual(fix_data["corrected_plate_number"], "30F-888.99")
        self.assertEqual(fix_data["matched_open_session_id"], sess_id)

        with self.SessionFactory() as db:
            audit = db.scalar(
                select(AuditLog)
                .where(AuditLog.action == "OPERATOR_CORRECTED_GATE_PLATE")
                .order_by(AuditLog.id.desc())
            )
            self.assertIsNotNone(audit)
            assert audit is not None
            self.assertIn("30F-888.90", audit.before_json or "")
            self.assertIn("30F-888.99", audit.after_json or "")

        # Subsequent exit check with corrected plate matches cleanly
        r_out = self.client.post(
            "/api/v1/gates/verify-exit",
            headers=op_hdr,
            json={
                "plate_number": "30F-888.99",
                "source_mode": "simulator",
                "confirm_exit_now": False,
            },
        )
        self.assertEqual(r_out.status_code, 200, r_out.text)
        self.assertTrue(r_out.json()["plate_matched"])
        self.assertEqual(r_out.json()["session_id"], sess_id)

    def test_04_incident_reporting_rbac_and_manual_barrier_close(self) -> None:
        user_hdr = self._login("0900000003")
        op_hdr = self._login("0900000002")

        # User cannot access gate camera verification or incident reporting
        r_forbid = self.client.post(
            "/api/v1/gates/incidents",
            headers=user_hdr,
            json={"title": "Test", "description": "Khong co quyen", "lane_direction": "in"},
        )
        self.assertEqual(r_forbid.status_code, 403)

        # Operator reports gate incident
        r_inc = self.client.post(
            "/api/v1/gates/incidents",
            headers=op_hdr,
            json={
                "title": "Barie cong ra ket cam bien",
                "description": "Xe 51A-123.45 da tra phi nhung can chan khong nang len.",
                "lane_direction": "out",
                "severity": "high",
                "plate_number": "51A-123.45",
            },
        )
        self.assertEqual(r_inc.status_code, 201, r_inc.text)
        inc_data = r_inc.json()
        self.assertTrue(inc_data["incident_code"].startswith("INC-"))
        self.assertEqual(inc_data["status"], "open")

        # List incidents returns the new alert
        r_list = self.client.get("/api/v1/gates/incidents", headers=op_hdr)
        self.assertEqual(r_list.status_code, 200, r_list.text)
        self.assertTrue(any(item["incident_code"] == inc_data["incident_code"] for item in r_list.json()))

        # Admin notification was queued
        with self.SessionFactory() as db:
            notifs = list(db.scalars(select(Notification).where(Notification.reference_type == "incident")))
            self.assertGreaterEqual(len(notifs), 1)
            barrier_out = db.scalar(
                select(Device).where(Device.device_type == "barrier", Device.lane_direction == "out")
            )
            assert barrier_out is not None
            barrier_out_id = barrier_out.id

        # Manual close barrier override records manual_close_barrier in mqtt_outbox
        r_close = self.client.post(
            "/api/v1/gates/manual-override",
            headers=op_hdr,
            json={
                "device_id": barrier_out_id,
                "lane_direction": "out",
                "action": "close",
                "reason": "Dong khan cap de kiem tra an toan cong ra",
            },
        )
        self.assertEqual(r_close.status_code, 200, r_close.text)
        with self.SessionFactory() as db:
            cmds = list(db.scalars(select(MqttOutbox).order_by(MqttOutbox.id.desc())))
            self.assertTrue(any("manual_close_barrier" in c.payload_json for c in cmds))


if __name__ == "__main__":
    unittest.main()
