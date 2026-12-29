"""Unit & integration tests for production deploy hardening (Round 1 + Round 2 P0/P1/P2 fixes)."""

import base64
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys
import tempfile
import unittest

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.api.v1.auth import reset_login_rate_limiter
from app.core.config import BACKEND_ROOT, Settings, get_settings
from app.core.database import begin_immediate, bootstrap_sqlite_wal, create_sqlite_engine, get_db
from app.core.security import sign_snapshot_filename
from app.core.storage import DEFAULT_STORAGE_ROOT
from app.main import app, create_app
from app.models.billing import Payment
from app.models.devices import Device, MqttOutbox
from app.models.operations import ParkingSession
from app.models.parking import ParkingSlot
from app.models.system import AuditLog
from app.models.vehicles import Vehicle
from app.services.gate_kiosk_state import gate_kiosk_state

REPO_ROOT = BACKEND_ROOT.parent
SCRIPTS_DIR = BACKEND_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from seed_demo import seed_demo_data  # noqa: E402

VALID_PROD_SECRET = "a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f61234"
TINY_PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)
TINY_PNG_DATA_URL = "data:image/png;base64," + base64.b64encode(TINY_PNG_BYTES).decode("ascii")


def _setup_temp_db(db_path: Path):
    prev_db = os.environ.get("SQLITE_DB_PATH")
    os.environ["SQLITE_DB_PATH"] = str(db_path)
    get_settings.cache_clear()
    try:
        alembic_cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
        command.upgrade(alembic_cfg, "head")
    finally:
        if prev_db is None:
            os.environ.pop("SQLITE_DB_PATH", None)
        else:
            os.environ["SQLITE_DB_PATH"] = prev_db
        get_settings.cache_clear()

    eng = create_sqlite_engine(f"sqlite+pysqlite:///{db_path.as_posix()}")
    bootstrap_sqlite_wal(eng)
    return eng, sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)


class ProductionHardeningTests(unittest.TestCase):
    def setUp(self) -> None:
        self._saved_env = {
            k: os.environ.get(k)
            for k in (
                "SQLITE_DB_PATH",
                "JWT_SECRET_KEY",
                "ENVIRONMENT",
                "SEPAY_API_KEY",
                "BANK_CODE",
                "BANK_ACCOUNT_NUMBER",
                "BANK_ACCOUNT_NAME",
                "AUTO_SEED_FIXED_ACCOUNTS",
            )
        }
        gate_kiosk_state.reset_kiosk_state()
        reset_login_rate_limiter()

    def tearDown(self) -> None:
        gate_kiosk_state.reset_kiosk_state()
        reset_login_rate_limiter()
        app.dependency_overrides.clear()
        for k, v in self._saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_settings.cache_clear()

    def test_01_swagger_disabled_and_fail_fast_guards_in_production(self) -> None:
        # 1. Production with valid strong secret & auto-seed disabled starts cleanly and hides Swagger
        prod_app = create_app(
            Settings(
                ENVIRONMENT="production",
                JWT_SECRET_KEY=VALID_PROD_SECRET,
                AUTO_SEED_FIXED_ACCOUNTS=False,
                ENABLE_BACKGROUND_WORKERS=False,
            )
        )
        prod_client = TestClient(prod_app)
        self.assertEqual(prod_client.get("/docs").status_code, 404)
        self.assertEqual(prod_client.get("/redoc").status_code, 404)
        self.assertEqual(prod_client.get("/openapi.json").status_code, 404)
        root_prod = prod_client.get("/")
        self.assertEqual(root_prod.status_code, 200)
        self.assertNotIn("docs_url", root_prod.json())

        # 2. Production refuses placeholder or short JWT_SECRET_KEY
        with self.assertRaises(RuntimeError):
            create_app(
                Settings(
                    ENVIRONMENT="production",
                    JWT_SECRET_KEY="replace_with_random_secret_at_least_32_chars",
                    AUTO_SEED_FIXED_ACCOUNTS=False,
                    ENABLE_BACKGROUND_WORKERS=False,
                )
            )
        with self.assertRaises(RuntimeError):
            create_app(
                Settings(
                    ENVIRONMENT="production",
                    JWT_SECRET_KEY="short-key",
                    AUTO_SEED_FIXED_ACCOUNTS=False,
                    ENABLE_BACKGROUND_WORKERS=False,
                )
            )

        # 3. Production refuses AUTO_SEED_FIXED_ACCOUNTS=True when default sample passwords remain
        with self.assertRaises(RuntimeError):
            create_app(
                Settings(
                    ENVIRONMENT="production",
                    JWT_SECRET_KEY=VALID_PROD_SECRET,
                    AUTO_SEED_FIXED_ACCOUNTS=True,
                    DEFAULT_ADMIN_PASSWORD="Admin@123456",
                    ENABLE_BACKGROUND_WORKERS=False,
                )
            )

        # 4. Development keeps Swagger enabled
        dev_app = create_app(Settings(ENVIRONMENT="development", ENABLE_BACKGROUND_WORKERS=False))
        dev_client = TestClient(dev_app)
        self.assertEqual(dev_client.get("/docs").status_code, 200)
        self.assertEqual(dev_client.get("/openapi.json").status_code, 200)

    def test_02_login_rate_limiter_uses_cf_connecting_ip_and_ignores_spoofed_xff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "rate_limit_test.db"
            eng, session_local = _setup_temp_db(db_path)

            def _override_get_db():
                db = session_local()
                try:
                    yield db
                finally:
                    db.close()

            app.dependency_overrides[get_db] = _override_get_db
            client = TestClient(app)

            try:
                for idx in range(10):
                    # Attacker changes X-Forwarded-For on every request, but CF-Connecting-IP stays real IP
                    resp = client.post(
                        "/api/v1/auth/login",
                        json={"phone": f"09887766{idx:02d}", "password": "WrongPassword!"},
                        headers={
                            "CF-Connecting-IP": "203.0.113.42",
                            "X-Forwarded-For": f"10.0.0.{idx + 1}",
                        },
                    )
                    self.assertEqual(resp.status_code, 401)

                blocked = client.post(
                    "/api/v1/auth/login",
                    json={"phone": "0911223344", "password": "WrongPassword!"},
                    headers={
                        "CF-Connecting-IP": "203.0.113.42",
                        "X-Forwarded-For": "10.0.0.99",
                    },
                )
                self.assertEqual(blocked.status_code, 429)
                self.assertIn("Retry-After", blocked.headers)

                # Different CF-Connecting-IP is not blocked
                other_client = client.post(
                    "/api/v1/auth/login",
                    json={"phone": "0911223344", "password": "WrongPassword!"},
                    headers={"CF-Connecting-IP": "198.51.100.99"},
                )
                self.assertEqual(other_client.status_code, 401)
            finally:
                app.dependency_overrides.clear()
                eng.dispose()

    def test_03_prepaid_on_user_does_not_open_barrier_but_kiosk_payment_does(self) -> None:
        os.environ["JWT_SECRET_KEY"] = VALID_PROD_SECRET
        os.environ["ENVIRONMENT"] = "development"
        os.environ["SEPAY_API_KEY"] = "sepay-key-test-123"
        os.environ["BANK_CODE"] = "MB"
        os.environ["BANK_ACCOUNT_NUMBER"] = "0123456789"
        os.environ["BANK_ACCOUNT_NAME"] = "NGUYEN VAN A"
        get_settings.cache_clear()

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "prepaid_barrier.db"
            eng, session_local = _setup_temp_db(db_path)
            seed_demo_data(session_factory=session_local, demo_password="DemoPass@123")

            def _override_get_db():
                db = session_local()
                try:
                    yield db
                finally:
                    db.close()

            app.dependency_overrides[get_db] = _override_get_db
            client = TestClient(app)

            try:
                op_tok = client.post("/api/v1/auth/login", json={"phone": "0900000002", "password": "DemoPass@123"}).json()["access_token"]
                u_tok = client.post("/api/v1/auth/login", json={"phone": "0900000003", "password": "DemoPass@123"}).json()["access_token"]
                op_hdr = {"Authorization": f"Bearer {op_tok}"}
                u_hdr = {"Authorization": f"Bearer {u_tok}"}

                with session_local() as db:
                    sens_in_id = db.scalar(select(Device.id).where(Device.device_code == "LOOP-IN-01"))
                    sens_out_id = db.scalar(select(Device.id).where(Device.device_code == "LOOP-OUT-01"))

                # Case A: User prepays on #/user while parked (Kiosk is idle) -> NO open_barrier in mqtt_outbox!
                s1 = client.post(
                    "/api/v1/gates/events",
                    headers=op_hdr,
                    json={
                        "device_id": sens_in_id,
                        "device_event_id": "PREPAID-IN-1",
                        "lane_direction": "in",
                        "event_type": "vehicle_passed_confirmed",
                        "sensor_confirmed": 1,
                        "detected_plate": "51A-123.45",
                    },
                ).json()["session_id"]

                pay1 = client.post(f"/api/v1/sessions/{s1}/payments", headers=u_hdr, json={"method": "qr_bank"}).json()
                r_wh1 = client.post(
                    "/api/v1/payments/webhook/sepay",
                    headers={"Authorization": "Apikey sepay-key-test-123"},
                    json={
                        "id": 70001,
                        "gateway": "MBBank",
                        "accountNumber": "0123456789",
                        "transferType": "in",
                        "transferAmount": pay1["amount_vnd"],
                        "content": pay1["transfer_content"],
                    },
                )
                self.assertEqual(r_wh1.status_code, 201, r_wh1.text)
                self.assertEqual(r_wh1.json()["session_status"], "paid_waiting_exit")
                self.assertFalse(r_wh1.json()["barrier_command_enqueued"])
                with session_local() as db:
                    self.assertEqual(db.scalar(select(func.count(MqttOutbox.id))), 0)

                # Close s1 cleanly
                client.post(
                    "/api/v1/gates/events",
                    headers=op_hdr,
                    json={
                        "device_id": sens_out_id,
                        "device_event_id": "PREPAID-OUT-1",
                        "lane_direction": "out",
                        "event_type": "vehicle_passed_confirmed",
                        "sensor_confirmed": 1,
                        "session_id": s1,
                    },
                )

                # Case B: Car arrives at exit gate Kiosk (waiting_payment) -> SePay webhook DOES enqueue open_barrier!
                s2 = client.post(
                    "/api/v1/gates/events",
                    headers=op_hdr,
                    json={
                        "device_id": sens_in_id,
                        "device_event_id": "KIOSK-IN-2",
                        "lane_direction": "in",
                        "event_type": "vehicle_passed_confirmed",
                        "sensor_confirmed": 1,
                        "detected_plate": "51A-123.45",
                    },
                ).json()["session_id"]

                eval_res = client.post(
                    "/api/v1/gates/exit/evaluate",
                    headers=op_hdr,
                    json={"plate_number": "51A-123.45", "face_verified": True, "face_confidence": 0.96},
                ).json()
                self.assertEqual(eval_res["decision"], "REQUIRE_PAYMENT")
                pay2 = eval_res["payment"]

                r_wh2 = client.post(
                    "/api/v1/payments/webhook/sepay",
                    headers={"Authorization": "Apikey sepay-key-test-123"},
                    json={
                        "id": 70002,
                        "gateway": "MBBank",
                        "accountNumber": "0123456789",
                        "transferType": "in",
                        "transferAmount": pay2["amount_vnd"],
                        "content": pay2["transfer_content"],
                    },
                )
                self.assertEqual(r_wh2.status_code, 201, r_wh2.text)
                self.assertTrue(r_wh2.json()["barrier_command_enqueued"])
                with session_local() as db:
                    self.assertEqual(db.scalar(select(func.count(MqttOutbox.id))), 1)
            finally:
                app.dependency_overrides.clear()
                eng.dispose()

    def test_04_prepaid_15m_grace_waives_bracket_jump_at_minute_65_and_finalizes_cleanly(self) -> None:
        os.environ["JWT_SECRET_KEY"] = VALID_PROD_SECRET
        os.environ["ENVIRONMENT"] = "development"
        get_settings.cache_clear()

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "grace_15m.db"
            eng, session_local = _setup_temp_db(db_path)
            seed_demo_data(session_factory=session_local, demo_password="DemoPass@123")

            def _override_get_db():
                db = session_local()
                try:
                    yield db
                finally:
                    db.close()

            app.dependency_overrides[get_db] = _override_get_db
            client = TestClient(app)

            try:
                op_tok = client.post("/api/v1/auth/login", json={"phone": "0900000002", "password": "DemoPass@123"}).json()["access_token"]
                u_tok = client.post("/api/v1/auth/login", json={"phone": "0900000003", "password": "DemoPass@123"}).json()["access_token"]
                op_hdr = {"Authorization": f"Bearer {op_tok}"}
                u_hdr = {"Authorization": f"Bearer {u_tok}"}

                with session_local() as db:
                    sens_in_id = db.scalar(select(Device.id).where(Device.device_code == "LOOP-IN-01"))
                    sens_out_id = db.scalar(select(Device.id).where(Device.device_code == "LOOP-OUT-01"))

                s_id = client.post(
                    "/api/v1/gates/events",
                    headers=op_hdr,
                    json={
                        "device_id": sens_in_id,
                        "device_event_id": "GRACE-IN-1",
                        "lane_direction": "in",
                        "event_type": "vehicle_passed_confirmed",
                        "sensor_confirmed": 1,
                        "detected_plate": "51A-123.45",
                    },
                ).json()["session_id"]

                # User prepays 20,000 VND (60m base bracket)
                pay = client.post(f"/api/v1/sessions/{s_id}/payments", headers=u_hdr, json={"method": "qr_bank"}).json()
                client.post(f"/api/v1/payments/{pay['id']}/confirm-demo", headers=u_hdr)

                # Simulate: checked in 65 minutes ago, paid 10 minutes ago (minute 55 -> exited minute 65, within 15m grace!)
                now = datetime.now(timezone.utc).replace(microsecond=0)
                with session_local() as db:
                    with begin_immediate(db):
                        sess = db.get(ParkingSession, s_id)
                        p_row = db.get(Payment, pay["id"])
                        sess.check_in_at = now - timedelta(minutes=65)
                        p_row.paid_at = now - timedelta(minutes=10)

                r_eval = client.post(
                    "/api/v1/gates/exit/evaluate",
                    headers=op_hdr,
                    json={"plate_number": "51A-123.45", "face_verified": True, "face_confidence": 0.97},
                )
                self.assertEqual(r_eval.status_code, 200, r_eval.text)
                data = r_eval.json()
                self.assertEqual(data["decision"], "ALLOW_EXIT_PREPAID")
                self.assertTrue(data["prepaid_within_15m"])
                self.assertEqual(data["remaining_vnd"], 0)
                self.assertEqual(data["total_fee_vnd"], 20000)
                self.assertTrue(data["barrier_opened"])

                # Exit sensor confirms passage at minute 65 -> completes cleanly at 20,000 VND (NOT exited_unpaid!)
                r_out = client.post(
                    "/api/v1/gates/events",
                    headers=op_hdr,
                    json={
                        "device_id": sens_out_id,
                        "device_event_id": "GRACE-OUT-1",
                        "lane_direction": "out",
                        "event_type": "vehicle_passed_confirmed",
                        "sensor_confirmed": 1,
                        "session_id": s_id,
                    },
                )
                self.assertEqual(r_out.status_code, 200, r_out.text)
                with session_local() as db:
                    closed = db.get(ParkingSession, s_id)
                    self.assertEqual(closed.status, "completed")
                    self.assertEqual(closed.final_fee_vnd, 20000)
            finally:
                app.dependency_overrides.clear()
                eng.dispose()

    def test_05_gate_snapshots_require_signed_url_or_staff_jwt(self) -> None:
        os.environ["JWT_SECRET_KEY"] = VALID_PROD_SECRET
        os.environ["ENVIRONMENT"] = "development"
        get_settings.cache_clear()

        created_files: list[Path] = []
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "snapshot_auth.db"
            eng, session_local = _setup_temp_db(db_path)
            seed_demo_data(session_factory=session_local, demo_password="DemoPass@123")

            def _override_get_db():
                db = session_local()
                try:
                    yield db
                finally:
                    db.close()

            app.dependency_overrides[get_db] = _override_get_db
            client = TestClient(app)

            try:
                op_tok = client.post("/api/v1/auth/login", json={"phone": "0900000002", "password": "DemoPass@123"}).json()["access_token"]
                u_tok = client.post("/api/v1/auth/login", json={"phone": "0900000003", "password": "DemoPass@123"}).json()["access_token"]
                op_hdr = {"Authorization": f"Bearer {op_tok}"}
                u_hdr = {"Authorization": f"Bearer {u_tok}"}

                res = client.post(
                    "/api/v1/gates/verify-entry",
                    headers=op_hdr,
                    json={
                        "plate_number": "51A-123.45",
                        "vehicle_type": "car",
                        "entry_face_image_base64": TINY_PNG_DATA_URL,
                        "entry_plate_image_base64": TINY_PNG_DATA_URL,
                        "source_mode": "simulator",
                    },
                )
                self.assertEqual(res.status_code, 201, res.text)
                signed_url = res.json()["entry_face_url"]
                bare_url = signed_url.split("?", 1)[0]
                fname = bare_url.rsplit("/", 1)[-1]
                created_files.append(DEFAULT_STORAGE_ROOT / "gates" / fname)
                plate_fname = res.json()["entry_plate_url"].split("?", 1)[0].rsplit("/", 1)[-1]
                created_files.append(DEFAULT_STORAGE_ROOT / "gates" / plate_fname)

                # 1. Anonymous bare URL -> 401
                self.assertEqual(client.get(bare_url).status_code, 401)

                # 2. Tampered signature -> 401
                self.assertEqual(client.get(f"{bare_url}?exp=9999999999&sig=deadbeef").status_code, 401)

                # 3. Regular user JWT -> 403
                self.assertEqual(client.get(bare_url, headers=u_hdr).status_code, 403)

                # 4. Valid Signed URL -> 200
                r_signed = client.get(signed_url)
                self.assertEqual(r_signed.status_code, 200)
                self.assertEqual(r_signed.content, TINY_PNG_BYTES)

                # 5. Operator JWT on bare URL -> 200
                r_staff = client.get(bare_url, headers=op_hdr)
                self.assertEqual(r_staff.status_code, 200)

                # 6. Expired signature -> 401
                exp_ts, sig = sign_snapshot_filename(fname, ttl_seconds=60)
                self.assertEqual(client.get(f"{bare_url}?exp={exp_ts - 3600}&sig={sig}").status_code, 401)
            finally:
                for p in created_files:
                    p.unlink(missing_ok=True)
                app.dependency_overrides.clear()
                eng.dispose()

    def test_06_sepay_webhook_ignores_wrong_account_and_duplicate_paid_with_audit_log(self) -> None:
        os.environ["JWT_SECRET_KEY"] = VALID_PROD_SECRET
        os.environ["ENVIRONMENT"] = "development"
        os.environ["SEPAY_API_KEY"] = "sepay-key-test-456"
        os.environ["BANK_CODE"] = "MB"
        os.environ["BANK_ACCOUNT_NUMBER"] = "0123456789"
        get_settings.cache_clear()

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "sepay_guard.db"
            eng, session_local = _setup_temp_db(db_path)
            seed_demo_data(session_factory=session_local, demo_password="DemoPass@123")

            def _override_get_db():
                db = session_local()
                try:
                    yield db
                finally:
                    db.close()

            app.dependency_overrides[get_db] = _override_get_db
            client = TestClient(app)

            try:
                op_tok = client.post("/api/v1/auth/login", json={"phone": "0900000002", "password": "DemoPass@123"}).json()["access_token"]
                u_tok = client.post("/api/v1/auth/login", json={"phone": "0900000003", "password": "DemoPass@123"}).json()["access_token"]
                op_hdr = {"Authorization": f"Bearer {op_tok}"}
                u_hdr = {"Authorization": f"Bearer {u_tok}"}

                with session_local() as db:
                    sens_in_id = db.scalar(select(Device.id).where(Device.device_code == "LOOP-IN-01"))

                s_id = client.post(
                    "/api/v1/gates/events",
                    headers=op_hdr,
                    json={
                        "device_id": sens_in_id,
                        "device_event_id": "SEPAY-GUARD-IN-1",
                        "lane_direction": "in",
                        "event_type": "vehicle_passed_confirmed",
                        "sensor_confirmed": 1,
                        "detected_plate": "51A-123.45",
                    },
                ).json()["session_id"]

                pay = client.post(f"/api/v1/sessions/{s_id}/payments", headers=u_hdr, json={"method": "qr_bank"}).json()

                # 1. Wrong bank accountNumber -> 201 ignored=True + SEPAY_ACCOUNT_MISMATCH audit log
                r_wrong_acc = client.post(
                    "/api/v1/payments/webhook/sepay",
                    headers={"Authorization": "Apikey sepay-key-test-456"},
                    json={
                        "id": 91001,
                        "gateway": "MBBank",
                        "accountNumber": "9999999999",
                        "transferType": "in",
                        "transferAmount": pay["amount_vnd"],
                        "content": pay["transfer_content"],
                    },
                )
                self.assertEqual(r_wrong_acc.status_code, 201, r_wrong_acc.text)
                self.assertTrue(r_wrong_acc.json()["success"])
                self.assertTrue(r_wrong_acc.json()["ignored"])

                # 2. First valid transfer settles payment
                r_ok = client.post(
                    "/api/v1/payments/webhook/sepay",
                    headers={"Authorization": "Apikey sepay-key-test-456"},
                    json={
                        "id": 91002,
                        "gateway": "MBBank",
                        "accountNumber": "0123456789",
                        "transferType": "in",
                        "transferAmount": pay["amount_vnd"],
                        "content": pay["transfer_content"],
                    },
                )
                self.assertEqual(r_ok.status_code, 201, r_ok.text)
                self.assertEqual(r_ok.json()["payment_status"], "paid")

                # 3. Second transfer with DIFFERENT SePay id & same SP0001 memo -> 201 ignored=True + audit alert (no 409 retry storm)
                r_dup_tx = client.post(
                    "/api/v1/payments/webhook/sepay",
                    headers={"Authorization": "Apikey sepay-key-test-456"},
                    json={
                        "id": 91003,
                        "gateway": "MBBank",
                        "accountNumber": "0123456789",
                        "transferType": "in",
                        "transferAmount": pay["amount_vnd"],
                        "content": pay["transfer_content"],
                    },
                )
                self.assertEqual(r_dup_tx.status_code, 201, r_dup_tx.text)
                self.assertTrue(r_dup_tx.json()["success"])
                self.assertTrue(r_dup_tx.json()["ignored"])

                with session_local() as db:
                    acc_log = db.scalar(select(AuditLog).where(AuditLog.action == "SEPAY_ACCOUNT_MISMATCH"))
                    dup_log = db.scalar(
                        select(AuditLog).where(AuditLog.action == "SEPAY_UNMATCHED_OR_DUPLICATE_TRANSFER")
                    )
                    self.assertIsNotNone(acc_log)
                    self.assertIsNotNone(dup_log)
            finally:
                app.dependency_overrides.clear()
                eng.dispose()

    def test_07_booking_rejects_past_and_future_booking_keeps_slot_available_today(self) -> None:
        os.environ["JWT_SECRET_KEY"] = VALID_PROD_SECRET
        os.environ["ENVIRONMENT"] = "development"
        get_settings.cache_clear()

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "booking_window.db"
            eng, session_local = _setup_temp_db(db_path)
            seed_demo_data(session_factory=session_local, demo_password="DemoPass@123")

            def _override_get_db():
                db = session_local()
                try:
                    yield db
                finally:
                    db.close()

            app.dependency_overrides[get_db] = _override_get_db
            client = TestClient(app)

            try:
                u_tok = client.post("/api/v1/auth/login", json={"phone": "0900000003", "password": "DemoPass@123"}).json()["access_token"]
                u_hdr = {"Authorization": f"Bearer {u_tok}"}

                with session_local() as db:
                    veh_id = db.scalar(select(Vehicle.id).where(Vehicle.plate_number == "51A-123.45"))
                    slot_a01_id = db.scalar(select(ParkingSlot.id).where(ParkingSlot.code == "A01"))

                now = datetime.now(timezone.utc).replace(microsecond=0)

                # 1. Booking 15 minutes in the past -> 400 BOOKING_START_IN_PAST
                r_past = client.post(
                    "/api/v1/bookings",
                    headers=u_hdr,
                    json={
                        "vehicle_id": veh_id,
                        "slot_id": slot_a01_id,
                        "reserved_start_at": (now - timedelta(minutes=15)).isoformat(),
                        "reserved_end_at": (now + timedelta(hours=1)).isoformat(),
                    },
                )
                self.assertEqual(r_past.status_code, 400, r_past.text)
                self.assertEqual(r_past.json()["code"], "BOOKING_START_IN_PAST")

                # 2. Booking tomorrow (+24h) -> 201 created, slot A01 stays 'available' today!
                r_tomorrow = client.post(
                    "/api/v1/bookings",
                    headers=u_hdr,
                    json={
                        "vehicle_id": veh_id,
                        "slot_id": slot_a01_id,
                        "reserved_start_at": (now + timedelta(hours=24)).isoformat(),
                        "reserved_end_at": (now + timedelta(hours=26)).isoformat(),
                    },
                )
                self.assertEqual(r_tomorrow.status_code, 201, r_tomorrow.text)

                with session_local() as db:
                    slot = db.get(ParkingSlot, slot_a01_id)
                    self.assertEqual(slot.status, "available")
            finally:
                app.dependency_overrides.clear()
                eng.dispose()

    def test_08_nginx_production_config_contains_gzip_cache_security_cf_real_ip_and_timeouts(self) -> None:
        nginx_conf = (REPO_ROOT / "infra" / "nginx" / "smart-parking.conf").read_text(encoding="utf-8")
        required_directives = [
            "server_tokens off;",
            "set_real_ip_from 127.0.0.1;",
            "real_ip_header CF-Connecting-IP;",
            "proxy_set_header CF-Connecting-IP $http_cf_connecting_ip;",
            "gzip on;",
            "client_max_body_size 5m;",
            'add_header X-Content-Type-Options "nosniff" always;',
            'add_header X-Frame-Options "SAMEORIGIN" always;',
            'add_header Referrer-Policy "strict-origin-when-cross-origin" always;',
            "location /assets/",
            "expires 30d;",
            'Cache-Control "public, immutable"',
            "location = /index.html",
            "no-cache, no-store, must-revalidate",
            "proxy_read_timeout",
        ]
        for directive in required_directives:
            self.assertIn(directive, nginx_conf, f"Missing Nginx directive: {directive}")


if __name__ == "__main__":
    unittest.main()
