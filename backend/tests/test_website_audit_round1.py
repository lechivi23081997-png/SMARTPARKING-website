"""Website Audit Round 1 verification tests: lifespan workers, webhook security, admin routes, CLI admin."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys
import tempfile
import unittest

from alembic import command
from alembic.config import Config
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import BACKEND_ROOT, get_settings
from app.core.database import begin_immediate, bootstrap_sqlite_wal, create_sqlite_engine, get_db
from app.main import app
from app.models.system import AuditLog

SCRIPTS_DIR = BACKEND_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from create_admin import create_admin_account  # noqa: E402


class WebsiteAuditRound1TestCase(unittest.TestCase):
    """Verify P0/P1 fixes from Website Audit Round 1."""

    TEST_JWT_SECRET = "test-audit-round1-ephemeral-signing-key-32b!"

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_audit_r1.db"
        self._saved_env = {
            key: os.environ.get(key)
            for key in (
                "SQLITE_DB_PATH",
                "JWT_SECRET_KEY",
                "ENVIRONMENT",
                "PAYMENT_WEBHOOK_SECRET",
                "ENABLE_BACKGROUND_WORKERS",
                "BOOKING_EXPIRY_INTERVAL_SECONDS",
                "MQTT_OUTBOX_INTERVAL_SECONDS",
                "FILE_DELETION_INTERVAL_SECONDS",
            )
        }

        os.environ["SQLITE_DB_PATH"] = str(self.db_path)
        os.environ["JWT_SECRET_KEY"] = self.TEST_JWT_SECRET
        os.environ["ENVIRONMENT"] = "development"
        os.environ["PAYMENT_WEBHOOK_SECRET"] = ""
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

    def _create_pending_payment_code(self, method: str = "qr_bank") -> tuple[str, int]:
        create_admin_account(
            phone="0999888001",
            password="AdminPass!123",
            full_name="Audit Admin",
            session_factory=self.SessionFactory,
        )
        admin_tok = self.client.post(
            "/api/v1/auth/login",
            json={"phone": "0999888001", "password": "AdminPass!123"},
        ).json()["access_token"]
        admin_hdr = {"Authorization": f"Bearer {admin_tok}"}

        self.client.post(
            "/api/v1/admin/operators",
            headers=admin_hdr,
            json={"phone": "0988888001", "password": "OpPass!123", "full_name": "Audit Op"},
        )
        op_tok = self.client.post(
            "/api/v1/auth/login",
            json={"phone": "0988888001", "password": "OpPass!123"},
        ).json()["access_token"]
        op_hdr = {"Authorization": f"Bearer {op_tok}"}

        user_tok = self.client.post(
            "/api/v1/auth/register",
            json={"phone": "0911888001", "password": "UserPass!123", "full_name": "Audit User"},
        ).json()["access_token"]
        user_hdr = {"Authorization": f"Bearer {user_tok}"}

        zone = self.client.post(
            "/api/v1/admin/parking/zones",
            headers=admin_hdr,
            json={"code": "W1", "name": "Webhook Zone", "vehicle_type": "car", "floor": "1"},
        ).json()
        slot = self.client.post(
            "/api/v1/admin/parking/slots",
            headers=admin_hdr,
            json={"zone_id": zone["id"], "code": "W1-01"},
        ).json()
        self.client.post(
            "/api/v1/admin/pricing",
            headers=admin_hdr,
            json={
                "vehicle_type": "car",
                "name": "Audit Pricing",
                "base_minutes": 120,
                "base_fee_vnd": 20000,
                "extra_unit_minutes": 60,
                "extra_unit_fee_vnd": 15000,
                "effective_from": "2026-01-01T00:00:00Z",
            },
        )
        veh = self.client.post(
            "/api/v1/vehicles",
            headers=user_hdr,
            json={"plate_number": "51H-555.66", "vehicle_type": "car"},
        ).json()
        dev = self.client.post(
            "/api/v1/admin/devices",
            headers=admin_hdr,
            json={
                "device_code": "W-BARRIER-01",
                "name": "Webhook Barrier",
                "device_type": "barrier",
                "zone_id": zone["id"],
                "lane_direction": "in",
            },
        ).json()

        t_in = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=20)
        ev = self.client.post(
            "/api/v1/gates/events",
            headers=op_hdr,
            json={
                "device_id": dev["id"],
                "device_event_id": "WH-TEST-IN-1",
                "lane_direction": "in",
                "event_type": "vehicle_passed_confirmed",
                "sensor_confirmed": 1,
                "vehicle_id": veh["id"],
                "slot_id": slot["id"],
                "occurred_at": t_in.isoformat(),
            },
        ).json()
        pay = self.client.post(
            f"/api/v1/sessions/{ev['session_id']}/payments",
            headers=user_hdr,
            json={"method": method},
        ).json()
        return str(pay["payment_code"]), int(pay["amount_vnd"])

    def test_01_admin_deletion_queue_route_not_duplicated(self) -> None:
        from app.api.v1.admin import router as admin_router

        admin_deletion = [
            r
            for r in admin_router.routes
            if isinstance(r, APIRoute) and r.path == "/admin/deletion-queue"
        ]
        self.assertEqual(len(admin_deletion), 1)

        collected: list[tuple[str, str]] = []

        def _walk(routes: list[object], prefix: str = "") -> None:
            for route in routes:
                if isinstance(route, APIRoute):
                    full_path = f"{prefix}{route.path}"
                    for method in route.methods:
                        collected.append((full_path, method))
                elif hasattr(route, "original_router"):
                    ctx = getattr(route, "include_context", None)
                    sub_prefix = getattr(ctx, "prefix", "") or ""
                    _walk(list(route.original_router.routes), f"{prefix}{sub_prefix}")

        _walk(list(app.routes))
        deletion_routes = [pair for pair in collected if pair == ("/api/v1/admin/deletion-queue", "GET")]
        self.assertEqual(len(deletion_routes), 1)

        seen_pairs: set[tuple[str, str]] = set()
        for pair in collected:
            self.assertNotIn(pair, seen_pairs, f"Duplicate route detected: {pair}")
            seen_pairs.add(pair)

    def test_02_payment_webhook_security_rules(self) -> None:
        pay_code, amount = self._create_pending_payment_code(method="qr_bank")
        payload = {
            "provider_tx_id": "SEC-TX-01",
            "idempotency_key": "SEC-IDEMP-01",
            "payment_code": pay_code,
            "amount_vnd": amount,
            "status": "success",
        }

        # 1. Real provider in development when PAYMENT_WEBHOOK_SECRET is blank -> 403
        os.environ["ENVIRONMENT"] = "development"
        os.environ["PAYMENT_WEBHOOK_SECRET"] = ""
        get_settings.cache_clear()
        r_no_cfg = self.client.post("/api/v1/payments/webhook/vietqr", json=payload)
        self.assertEqual(r_no_cfg.status_code, 403)
        self.assertEqual(r_no_cfg.json()["code"], "WEBHOOK_SECRET_NOT_CONFIGURED")

        # 2. Real provider with configured secret: missing or wrong header -> 401
        os.environ["PAYMENT_WEBHOOK_SECRET"] = "super-secret-vietqr-token"
        get_settings.cache_clear()
        r_missing = self.client.post("/api/v1/payments/webhook/vietqr", json=payload)
        self.assertEqual(r_missing.status_code, 401)
        self.assertEqual(r_missing.json()["code"], "INVALID_WEBHOOK_SECRET")

        r_wrong = self.client.post(
            "/api/v1/payments/webhook/vietqr",
            headers={"X-Webhook-Secret": "wrong-secret"},
            json=payload,
        )
        self.assertEqual(r_wrong.status_code, 401)

        # 3. Mock provider blocked in production -> 403
        os.environ["ENVIRONMENT"] = "production"
        get_settings.cache_clear()
        r_prod_mock = self.client.post("/api/v1/payments/webhook/mock_payment", json=payload)
        self.assertEqual(r_prod_mock.status_code, 403)
        self.assertEqual(r_prod_mock.json()["code"], "MOCK_WEBHOOK_FORBIDDEN")

        r_prod_mock2 = self.client.post("/api/v1/payments/webhook/mock", json=payload)
        self.assertEqual(r_prod_mock2.status_code, 403)

        # 4. Real provider with matching X-Webhook-Secret succeeds even in production -> 200
        r_ok = self.client.post(
            "/api/v1/payments/webhook/vietqr",
            headers={"X-Webhook-Secret": "super-secret-vietqr-token"},
            json=payload,
        )
        self.assertEqual(r_ok.status_code, 200, r_ok.text)
        self.assertEqual(r_ok.json()["payment"]["status"], "paid")

    def test_03_fastapi_lifespan_startup_and_clean_shutdown(self) -> None:
        os.environ["ENABLE_BACKGROUND_WORKERS"] = "true"
        os.environ["BOOKING_EXPIRY_INTERVAL_SECONDS"] = "60"
        os.environ["MQTT_OUTBOX_INTERVAL_SECONDS"] = "60"
        os.environ["FILE_DELETION_INTERVAL_SECONDS"] = "60"
        get_settings.cache_clear()

        with TestClient(app) as live_client:
            resp = live_client.get("/api/v1/health")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()["status"], "ok")

    def test_04_create_admin_cli_helper_creates_admin_and_audit_log(self) -> None:
        acc = create_admin_account(
            phone="0900123456",
            password="StrongAdmin!2026",
            full_name="CLI Bootstrap Admin",
            email="admin-cli@example.com",
            session_factory=self.SessionFactory,
        )
        self.assertEqual(acc.phone, "0900123456")

        # Duplicate phone rejected cleanly
        with self.assertRaises(ValueError):
            create_admin_account(
                phone="0900123456",
                password="StrongAdmin!2026",
                full_name="Duplicate Admin",
                session_factory=self.SessionFactory,
            )

        # Login succeeds via Argon2id hash & returns admin role
        login = self.client.post(
            "/api/v1/auth/login",
            json={"phone": "0900123456", "password": "StrongAdmin!2026"},
        )
        self.assertEqual(login.status_code, 200, login.text)
        self.assertEqual(login.json()["account"]["role"], "admin")

        # Audit log recorded
        with self.SessionFactory() as db:
            logs = db.query(AuditLog).filter_by(action="CLI_CREATED_ADMIN").all()
            self.assertEqual(len(logs), 1)
            self.assertEqual(logs[0].entity_id, str(acc.id))


if __name__ == "__main__":
    unittest.main()
