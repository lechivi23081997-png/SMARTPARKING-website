"""Stages 4-6 tests: Gate/MQTT Simulator, Concurrency/WAL Locking, Backup/Restore, and GPIO Safety."""

from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sqlite3
import sys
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
from app.workers.mqtt_outbox_worker import MqttOutboxWorker

REPO_ROOT = BACKEND_ROOT.parent
EDGE_PI_ROOT = REPO_ROOT / "edge-pi"
INFRA_SCRIPTS_ROOT = REPO_ROOT / "infra" / "scripts"
for extra_path in (str(EDGE_PI_ROOT), str(INFRA_SCRIPTS_ROOT)):
    if extra_path not in sys.path:
        sys.path.insert(0, extra_path)

from backup_sqlite import backup_sqlite_database, restore_sqlite_database  # noqa: E402
from runtime.hardware import RaspberryPiGpioDriver  # noqa: E402
from simulator import GateLaneSimulator  # noqa: E402


class Stage04To06SimulatorE2EBackupTestCase(unittest.TestCase):
    """Verify Gate Simulator, Edge Safe Mode, SQLite WAL concurrency, and Online Backup/Restore."""

    TEST_JWT_SECRET = "test-stage-04-06-ephemeral-signing-key-32b!"
    TEST_WEBHOOK_SECRET = "test-stage-04-06-webhook-secret-key"

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_e2e.db"
        self._prev_sqlite_path = os.environ.get("SQLITE_DB_PATH")
        self._prev_jwt_secret = os.environ.get("JWT_SECRET_KEY")
        self._prev_webhook_secret = os.environ.get("PAYMENT_WEBHOOK_SECRET")

        os.environ["SQLITE_DB_PATH"] = str(self.db_path)
        os.environ["JWT_SECRET_KEY"] = self.TEST_JWT_SECRET
        os.environ["PAYMENT_WEBHOOK_SECRET"] = self.TEST_WEBHOOK_SECRET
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

        if self._prev_webhook_secret is None:
            os.environ.pop("PAYMENT_WEBHOOK_SECRET", None)
        else:
            os.environ["PAYMENT_WEBHOOK_SECRET"] = self._prev_webhook_secret

        get_settings.cache_clear()
        self.tmpdir.cleanup()

    @staticmethod
    def _auth(token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def _seed_admin_operator_lot(self) -> dict[str, object]:
        with self.SessionFactory() as db:
            with begin_immediate(db):
                role_admin = db.query(Role).filter_by(code="admin").one()
                admin = Account(
                    role_id=role_admin.id,
                    phone="0999444000",
                    password_hash=hash_password("AdminPass!123"),
                    status="active",
                )
                db.add(admin)
                db.flush()
                db.add(UserProfile(account_id=admin.id, full_name="E2E Admin"))

        admin_token = self.client.post(
            "/api/v1/auth/login",
            json={"phone": "0999444000", "password": "AdminPass!123"},
        ).json()["access_token"]

        self.client.post(
            "/api/v1/admin/operators",
            headers=self._auth(admin_token),
            json={"phone": "0988444000", "password": "OpPass!123", "full_name": "E2E Operator"},
        )
        op_token = self.client.post(
            "/api/v1/auth/login",
            json={"phone": "0988444000", "password": "OpPass!123"},
        ).json()["access_token"]

        zone = self.client.post(
            "/api/v1/admin/parking/zones",
            headers=self._auth(admin_token),
            json={"code": "E1", "name": "E2E Zone", "vehicle_type": "car", "floor": "1"},
        ).json()
        slot = self.client.post(
            "/api/v1/admin/parking/slots",
            headers=self._auth(admin_token),
            json={"zone_id": zone["id"], "code": "E1-01"},
        ).json()
        self.client.post(
            "/api/v1/admin/pricing",
            headers=self._auth(admin_token),
            json={
                "vehicle_type": "car",
                "name": "E2E Pricing",
                "base_minutes": 120,
                "base_fee_vnd": 20000,
                "extra_unit_minutes": 60,
                "extra_unit_fee_vnd": 15000,
                "effective_from": "2026-01-01T00:00:00Z",
            },
        )
        barrier = self.client.post(
            "/api/v1/admin/devices",
            headers=self._auth(admin_token),
            json={
                "device_code": "SIM-BARRIER-01",
                "name": "Simulated Main Barrier",
                "device_type": "barrier",
                "zone_id": zone["id"],
                "lane_direction": "both",
            },
        ).json()
        return {
            "admin_token": admin_token,
            "op_token": op_token,
            "zone_id": zone["id"],
            "slot_id": slot["id"],
            "barrier_id": barrier["id"],
        }

    def test_01_simulator_full_entry_payment_exit_and_safe_mode(self) -> None:
        env = self._seed_admin_operator_lot()
        op_token = str(env["op_token"])

        user_reg = self.client.post(
            "/api/v1/auth/register",
            json={"phone": "0911444001", "password": "UserPass!123", "full_name": "E2E Driver"},
        ).json()
        user_token = user_reg["access_token"]

        self.client.post(
            "/api/v1/vehicles",
            headers=self._auth(user_token),
            json={"plate_number": "51A-444.55", "vehicle_type": "car"},
        )

        sim = GateLaneSimulator(
            http_client=self.client,
            auth_token=op_token,
            device_id=int(env["barrier_id"]),
        )
        hb = sim.send_heartbeat(status="online")
        self.assertEqual(hb["status"], "online")

        plate_res = sim.ai.detect_license_plate("51a-444.55")
        self.assertTrue(plate_res.simulated)

        # Offline safe mode blocks local actuation
        sim.edge.set_connection_state(connected=False)
        self.assertTrue(sim.edge.safe_mode)

        # Walk-in authorized & open command queued in durable outbox
        wi = self.client.post(
            "/api/v1/gates/walk-in/entry",
            headers=self._auth(op_token),
            json={"plate_number": plate_res.plate_number, "vehicle_type": "car", "operator_verified": True},
        ).json()
        self.assertTrue(wi["allowed"])
        sim.command_barrier_open(lane_direction="in", plate_number=plate_res.plate_number)

        dispatched_payloads: list[str] = []
        MqttOutboxWorker().dispatch_pending(
            self.SessionFactory,
            lambda _topic, payload: dispatched_payloads.append(payload),
        )
        self.assertEqual(len(dispatched_payloads), 1)

        # While disconnected, Edge refuses barrier command in safe_mode
        blocked_ack = sim.edge.handle_command(dispatched_payloads[0])
        self.assertTrue(blocked_ack.safe_mode_blocked)
        self.assertFalse(sim.driver.is_open)

        # Reconnect -> command executes once, duplicate ignored idempotently, ACK sent
        sim.edge.set_connection_state(connected=True)
        ack1 = sim.edge.handle_command(dispatched_payloads[0])
        self.assertTrue(ack1.barrier_opened)
        self.assertFalse(ack1.duplicate)

        ack_dup = sim.edge.handle_command(dispatched_payloads[0])
        self.assertTrue(ack_dup.duplicate)
        self.assertFalse(ack_dup.barrier_opened)
        self.assertEqual(len(sim.driver.open_history), 1)

        ack_res = sim.ack_backend_command(ack1.command_id)
        self.assertEqual(ack_res["status"], "acked")

        # ACK alone does NOT create session or occupy slot
        self.assertEqual(self.client.get("/api/v1/sessions/me", headers=self._auth(user_token)).json(), [])

        # Physical loop-sensor passage opens session & marks slot occupied
        t_in = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=30)
        in_ev = sim.confirm_vehicle_passage(
            lane_direction="in",
            plate_number=plate_res.plate_number,
            slot_id=int(wi["allocated_slot_id"]),
            occurred_at=t_in,
        )
        sid = in_ev["session_id"]
        self.assertIsNotNone(sid)
        self.assertFalse(sim.driver.is_open)

        # Pay & verify paid_waiting_exit before exit sensor
        pay = self.client.post(
            f"/api/v1/sessions/{sid}/payments",
            headers=self._auth(user_token),
            json={"method": "qr_bank"},
        ).json()
        wh_resp = self.client.post(
            "/api/v1/payments/webhook/vietqr",
            headers={"X-Webhook-Secret": self.TEST_WEBHOOK_SECRET},
            json={
                "provider_tx_id": "SIM-TX-1",
                "idempotency_key": "SIM-IDEMP-1",
                "payment_code": pay["payment_code"],
                "amount_vnd": pay["amount_vnd"],
                "status": "success",
            },
        )
        self.assertEqual(wh_resp.status_code, 200, wh_resp.text)

        # Open exit barrier & confirm exit sensor -> completed & slot released
        sim.command_barrier_open(lane_direction="out", plate_number=plate_res.plate_number, session_id=sid)
        exit_payloads: list[str] = []
        MqttOutboxWorker().dispatch_pending(
            self.SessionFactory,
            lambda _t, p: exit_payloads.append(p),
        )
        ack_exit = sim.edge.handle_command(exit_payloads[0])
        sim.ack_backend_command(ack_exit.command_id)
        sim.confirm_vehicle_passage(
            lane_direction="out",
            session_id=sid,
            occurred_at=t_in + timedelta(minutes=45),
        )

        sess_final = self.client.get("/api/v1/sessions/me", headers=self._auth(user_token)).json()[0]
        self.assertEqual(sess_final["status"], "completed")
        self.assertEqual(
            self.client.get("/api/v1/parking/slots", headers=self._auth(op_token)).json()[0]["status"],
            "available",
        )

    def test_02_concurrent_booking_and_sqlite_wal_locking(self) -> None:
        env = self._seed_admin_operator_lot()
        slot_id = int(env["slot_id"])

        tokens: list[tuple[str, int]] = []
        for idx in range(4):
            reg = self.client.post(
                "/api/v1/auth/register",
                json={"phone": f"094400000{idx}", "password": "UserPass!123", "full_name": f"Conc {idx}"},
            ).json()
            tok = reg["access_token"]
            veh = self.client.post(
                "/api/v1/vehicles",
                headers=self._auth(tok),
                json={"plate_number": f"51C-100.0{idx}", "vehicle_type": "car"},
            ).json()
            tokens.append((tok, veh["id"]))

        start = (datetime.now(timezone.utc) + timedelta(hours=2)).replace(microsecond=0).isoformat()
        end = (datetime.now(timezone.utc) + timedelta(hours=4)).replace(microsecond=0).isoformat()

        def try_book(item: tuple[str, int]) -> int:
            tok, vid = item
            resp = self.client.post(
                "/api/v1/bookings",
                headers=self._auth(tok),
                json={
                    "vehicle_id": vid,
                    "slot_id": slot_id,
                    "reserved_start_at": start,
                    "reserved_end_at": end,
                },
            )
            return resp.status_code

        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = list(pool.map(try_book, tokens))

        self.assertEqual(sorted(statuses), [201, 409, 409, 409])

    def test_03_online_sqlite_backup_and_restore_integrity(self) -> None:
        env = self._seed_admin_operator_lot()
        user_reg = self.client.post(
            "/api/v1/auth/register",
            json={"phone": "0955000001", "password": "UserPass!123", "full_name": "Backup Driver"},
        ).json()
        self.client.post(
            "/api/v1/vehicles",
            headers=self._auth(user_reg["access_token"]),
            json={"plate_number": "51D-909.09", "vehicle_type": "car"},
        )
        self.assertIsNotNone(env["slot_id"])

        backup_path = Path(self.tmpdir.name) / "backups" / "smart_parking_backup.db"
        restored_path = Path(self.tmpdir.name) / "restored" / "smart_parking_restored.db"

        b_info = backup_sqlite_database(self.db_path, backup_path)
        self.assertEqual(b_info["integrity_check"], "ok")
        self.assertTrue(backup_path.exists())

        r_info = restore_sqlite_database(backup_path, restored_path)
        self.assertEqual(r_info["integrity_check"], "ok")

        src_conn = sqlite3.connect(str(self.db_path))
        dst_conn = sqlite3.connect(str(restored_path))
        try:
            for table in ("accounts", "vehicles", "parking_slots", "audit_logs"):
                src_count = src_conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                dst_count = dst_conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                self.assertEqual(src_count, dst_count)
                self.assertGreater(dst_count, 0)
        finally:
            dst_conn.close()
            src_conn.close()

    def test_04_gpio_safety_guard_blocks_unconfirmed_hardware_actuation(self) -> None:
        gpio = RaspberryPiGpioDriver(gpio_enabled=False)
        self.assertFalse(gpio.is_simulated)
        with self.assertRaises(RuntimeError):
            gpio.open_barrier("in", "CMD-TEST-UNSAFE")


if __name__ == "__main__":
    unittest.main()
