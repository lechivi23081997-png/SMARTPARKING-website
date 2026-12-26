"""Stage 03C.4 tests for Sessions, Payments, Refunds, Gate Events, Devices/Cameras & MQTT Outbox."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile
import unittest

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import BACKEND_ROOT, get_settings
from app.core.database import begin_immediate, bootstrap_sqlite_wal, create_sqlite_engine, get_db
from app.core.security import hash_password
from app.main import app
from app.models.accounts import Account, Role, UserProfile
from app.models.billing import Payment
from app.models.devices import MqttOutbox
from app.models.operations import ParkingSession
from app.workers.mqtt_outbox_worker import MqttOutboxWorker


class Stage03C4SessionsPaymentsGatesMqttTestCase(unittest.TestCase):
    """Full unit, worker, migration 0003, and FastAPI TestClient/RBAC verification."""

    TEST_JWT_SECRET = "test-stage-03c4-ephemeral-signing-key-32bytes!"
    TEST_WEBHOOK_SECRET = "test-stage-03c4-webhook-secret-key"

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_stage_03c4.db"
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

    def _setup_actors_and_lot(self) -> dict[str, object]:
        with self.SessionFactory() as db:
            with begin_immediate(db):
                role_admin = db.query(Role).filter_by(code="admin").one()
                admin_acc = Account(
                    role_id=role_admin.id,
                    phone="0999222000",
                    password_hash=hash_password("AdminPass!123"),
                    status="active",
                )
                db.add(admin_acc)
                db.flush()
                db.add(UserProfile(account_id=admin_acc.id, full_name="Admin 03C4"))

        admin_token = self.client.post(
            "/api/v1/auth/login",
            json={"phone": "0999222000", "password": "AdminPass!123"},
        ).json()["access_token"]

        self.client.post(
            "/api/v1/admin/operators",
            headers=self._auth(admin_token),
            json={"phone": "0988222000", "password": "OpPass!123", "full_name": "Operator 1"},
        )
        op_token = self.client.post(
            "/api/v1/auth/login",
            json={"phone": "0988222000", "password": "OpPass!123"},
        ).json()["access_token"]

        u_reg = self.client.post(
            "/api/v1/auth/register",
            json={"phone": "0911222001", "password": "UserPass!123", "full_name": "Driver A"},
        ).json()
        user_token = u_reg["access_token"]
        user_id = u_reg["account"]["id"]

        zone = self.client.post(
            "/api/v1/admin/parking/zones",
            headers=self._auth(admin_token),
            json={"code": "A", "name": "Zone A", "vehicle_type": "car", "floor": "1"},
        ).json()
        slot = self.client.post(
            "/api/v1/admin/parking/slots",
            headers=self._auth(admin_token),
            json={"zone_id": zone["id"], "code": "A-01"},
        ).json()
        self.client.post(
            "/api/v1/admin/pricing",
            headers=self._auth(admin_token),
            json={
                "vehicle_type": "car",
                "name": "Car MVP",
                "base_minutes": 120,
                "base_fee_vnd": 20000,
                "extra_unit_minutes": 60,
                "extra_unit_fee_vnd": 15000,
                "effective_from": "2026-01-01T00:00:00Z",
            },
        )
        vehicle = self.client.post(
            "/api/v1/vehicles",
            headers=self._auth(user_token),
            json={"plate_number": "51A-888.88", "vehicle_type": "car"},
        ).json()

        return {
            "admin_token": admin_token,
            "op_token": op_token,
            "user_token": user_token,
            "user_id": user_id,
            "zone_id": zone["id"],
            "slot_id": slot["id"],
            "vehicle_id": vehicle["id"],
        }

    def test_01_migration_0003_mqtt_outbox_upgrade_downgrade_upgrade(self) -> None:
        self.engine.dispose()
        command.downgrade(self.alembic_cfg, "0002_auth_token_revocation")
        eng2 = create_sqlite_engine(f"sqlite+pysqlite:///{self.db_path.as_posix()}")
        try:
            self.assertNotIn("mqtt_outbox", inspect(eng2).get_table_names())
            self.assertIn("revoked_tokens", inspect(eng2).get_table_names())
        finally:
            eng2.dispose()

        command.upgrade(self.alembic_cfg, "head")
        self.engine = create_sqlite_engine(f"sqlite+pysqlite:///{self.db_path.as_posix()}")
        bootstrap_sqlite_wal(self.engine)
        self.SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        self.assertIn("mqtt_outbox", inspect(self.engine).get_table_names())

    def test_02_devices_cameras_reject_slot_sensor_and_heartbeat(self) -> None:
        ctx = self._setup_actors_and_lot()
        admin_token = str(ctx["admin_token"])
        op_token = str(ctx["op_token"])

        # Reject slot_sensor
        bad_dev = self.client.post(
            "/api/v1/admin/devices",
            headers=self._auth(admin_token),
            json={"device_code": "SLOT-01", "name": "Slot Sensor", "device_type": "slot_sensor"},
        )
        self.assertEqual(bad_dev.status_code, 422)

        # Operator cannot create devices -> 403
        self.assertEqual(
            self.client.post(
                "/api/v1/admin/devices",
                headers=self._auth(op_token),
                json={"device_code": "CAM-IN-01", "name": "Entry Cam", "device_type": "camera", "lane_direction": "in"},
            ).status_code,
            403,
        )

        # Create camera device + camera config + heartbeat
        cam_dev = self.client.post(
            "/api/v1/admin/devices",
            headers=self._auth(admin_token),
            json={
                "device_code": "CAM-IN-01",
                "name": "Entry Cam",
                "device_type": "camera",
                "zone_id": ctx["zone_id"],
                "lane_direction": "in",
            },
        )
        self.assertEqual(cam_dev.status_code, 201, cam_dev.text)
        cam_dev_id = cam_dev.json()["id"]

        cam_cfg = self.client.post(
            "/api/v1/admin/cameras",
            headers=self._auth(admin_token),
            json={
                "device_id": cam_dev_id,
                "stream_url": "rtsp://edge-pi.local/cam-in-01",
                "resolution": "1920x1080",
                "fps": 25,
                "confidence_threshold": 0.9,
            },
        )
        self.assertEqual(cam_cfg.status_code, 201, cam_cfg.text)

        hb = self.client.post(
            f"/api/v1/gates/devices/{cam_dev_id}/heartbeat",
            headers=self._auth(op_token),
            json={"status": "online", "firmware_version": "1.2.0"},
        )
        self.assertEqual(hb.status_code, 200)
        self.assertEqual(hb.json()["status"], "online")
        self.assertIsNotNone(hb.json()["last_heartbeat_at"])

    def test_03_full_entry_payment_exit_and_mvp_payment_rules(self) -> None:
        ctx = self._setup_actors_and_lot()
        admin_token = str(ctx["admin_token"])
        op_token = str(ctx["op_token"])
        user_token = str(ctx["user_token"])

        gate_in = self.client.post(
            "/api/v1/admin/devices",
            headers=self._auth(admin_token),
            json={
                "device_code": "GATE-IN-01",
                "name": "Entry Barrier",
                "device_type": "barrier",
                "zone_id": ctx["zone_id"],
                "lane_direction": "in",
            },
        ).json()
        gate_out = self.client.post(
            "/api/v1/admin/devices",
            headers=self._auth(admin_token),
            json={
                "device_code": "GATE-OUT-01",
                "name": "Exit Barrier",
                "device_type": "barrier",
                "zone_id": ctx["zone_id"],
                "lane_direction": "out",
            },
        ).json()

        # Invalid sensor_confirmed=1 with barrier_open_commanded -> 422
        bad_sensor = self.client.post(
            "/api/v1/gates/events",
            headers=self._auth(op_token),
            json={
                "device_id": gate_in["id"],
                "device_event_id": "EVT-BAD-01",
                "lane_direction": "in",
                "event_type": "barrier_open_commanded",
                "sensor_confirmed": 1,
            },
        )
        self.assertEqual(bad_sensor.status_code, 422)

        # Valid barrier_open_commanded enqueues MqttOutbox, does NOT create session or occupy slot
        cmd_evt = self.client.post(
            "/api/v1/gates/events",
            headers=self._auth(op_token),
            json={
                "device_id": gate_in["id"],
                "device_event_id": "EVT-OPEN-01",
                "lane_direction": "in",
                "event_type": "barrier_open_commanded",
                "detected_plate": "51A-888.88",
            },
        )
        self.assertEqual(cmd_evt.status_code, 200, cmd_evt.text)
        self.assertEqual(self.client.get("/api/v1/sessions/me", headers=self._auth(user_token)).json(), [])
        self.assertEqual(
            self.client.get("/api/v1/parking/slots", headers=self._auth(op_token)).json()[0]["status"],
            "available",
        )

        # Sensor confirmation at T0 (60m ago) -> creates active session and marks slot occupied
        t_in = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=60)
        in_payload = {
            "device_id": gate_in["id"],
            "device_event_id": "EVT-IN-PASS-01",
            "lane_direction": "in",
            "event_type": "vehicle_passed_confirmed",
            "sensor_confirmed": 1,
            "vehicle_id": ctx["vehicle_id"],
            "slot_id": ctx["slot_id"],
            "detected_plate": "51A-888.88",
            "occurred_at": t_in.isoformat(),
        }
        in_evt = self.client.post("/api/v1/gates/events", headers=self._auth(op_token), json=in_payload)
        self.assertEqual(in_evt.status_code, 200, in_evt.text)
        session_id = in_evt.json()["session_id"]
        self.assertIsNotNone(session_id)

        # Duplicate MQTT event is idempotent (no duplicate session or error)
        in_evt_dup = self.client.post("/api/v1/gates/events", headers=self._auth(op_token), json=in_payload)
        self.assertEqual(in_evt_dup.status_code, 200)
        self.assertEqual(in_evt_dup.json()["id"], in_evt.json()["id"])
        self.assertEqual(len(self.client.get("/api/v1/sessions/me", headers=self._auth(user_token)).json()), 1)
        self.assertEqual(
            self.client.get("/api/v1/parking/slots", headers=self._auth(op_token)).json()[0]["status"],
            "occupied",
        )

        # cash payment rejected -> 422; Operator cannot initiate payment -> 403
        self.assertEqual(
            self.client.post(
                f"/api/v1/sessions/{session_id}/payments",
                headers=self._auth(user_token),
                json={"method": "cash"},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/sessions/{session_id}/payments",
                headers=self._auth(op_token),
                json={"method": "qr_bank"},
            ).status_code,
            403,
        )

        # User creates qr_bank payment -> simulates expiry -> reissue-qr creates new invoice
        pay1 = self.client.post(
            f"/api/v1/sessions/{session_id}/payments",
            headers=self._auth(user_token),
            json={"method": "qr_bank"},
        )
        self.assertEqual(pay1.status_code, 201, pay1.text)
        pay1_id = pay1.json()["id"]
        self.assertEqual(pay1.json()["amount_vnd"], 20000)

        with self.SessionFactory() as db:
            with begin_immediate(db):
                p_row = db.get(Payment, pay1_id)
                p_row.expires_at = datetime(2020, 1, 1, tzinfo=timezone.utc)

        pay2 = self.client.post(
            f"/api/v1/payments/{pay1_id}/reissue-qr",
            headers=self._auth(user_token),
        )
        self.assertEqual(pay2.status_code, 201, pay2.text)
        pay2_id = pay2.json()["id"]
        pay2_code = pay2.json()["payment_code"]

        # Webhook settles pay2 -> session becomes paid_waiting_exit, SLOT MUST REMAIN OCCUPIED!
        wh_payload = {
            "provider_tx_id": "BANK-TX-1001",
            "idempotency_key": "IDEMP-1001",
            "payment_code": pay2_code,
            "amount_vnd": 20000,
            "status": "success",
        }
        wh_headers = {"X-Webhook-Secret": self.TEST_WEBHOOK_SECRET}
        wh1 = self.client.post("/api/v1/payments/webhook/vietqr", headers=wh_headers, json=wh_payload)
        self.assertEqual(wh1.status_code, 200, wh1.text)
        self.assertFalse(wh1.json()["idempotent_replay"])
        self.assertEqual(wh1.json()["payment"]["status"], "paid")

        wh2 = self.client.post("/api/v1/payments/webhook/vietqr", headers=wh_headers, json=wh_payload)
        self.assertEqual(wh2.status_code, 200)
        self.assertTrue(wh2.json()["idempotent_replay"])

        my_sess = self.client.get("/api/v1/sessions/me", headers=self._auth(user_token)).json()[0]
        self.assertEqual(my_sess["status"], "paid_waiting_exit")
        self.assertEqual(
            self.client.get("/api/v1/parking/slots", headers=self._auth(op_token)).json()[0]["status"],
            "occupied",
        )

        # Exit sensor confirmation within 2h bracket -> session completed & slot released to available!
        t_out = t_in + timedelta(minutes=90)
        out_evt = self.client.post(
            "/api/v1/gates/events",
            headers=self._auth(op_token),
            json={
                "device_id": gate_out["id"],
                "device_event_id": "EVT-OUT-PASS-01",
                "lane_direction": "out",
                "event_type": "vehicle_passed_confirmed",
                "sensor_confirmed": 1,
                "session_id": session_id,
                "occurred_at": t_out.isoformat(),
            },
        )
        self.assertEqual(out_evt.status_code, 200, out_evt.text)
        sess_done = self.client.get("/api/v1/sessions/me", headers=self._auth(user_token)).json()[0]
        self.assertEqual(sess_done["status"], "completed")
        self.assertEqual(sess_done["final_fee_vnd"], 20000)
        self.assertEqual(
            self.client.get("/api/v1/parking/slots", headers=self._auth(op_token)).json()[0]["status"],
            "available",
        )

        # Admin inspect payment detail & refund lifecycle + cap trigger
        detail = self.client.get(
            f"/api/v1/admin/payments/{pay2_id}",
            headers=self._auth(admin_token),
        )
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(len(detail.json()["transactions"]), 1)

        over_refund = self.client.post(
            "/api/v1/refunds",
            headers=self._auth(user_token),
            json={"payment_id": pay2_id, "amount_vnd": 25000, "reason": "Exceeds paid amount"},
        )
        self.assertEqual(over_refund.status_code, 409)
        self.assertEqual(over_refund.json()["code"], "REFUND_EXCEEDS_PAID_AMOUNT")

        ok_refund = self.client.post(
            "/api/v1/refunds",
            headers=self._auth(user_token),
            json={"payment_id": pay2_id, "amount_vnd": 5000, "reason": "Promo adjustment"},
        )
        self.assertEqual(ok_refund.status_code, 201, ok_refund.text)
        rf_id = ok_refund.json()["id"]

        rf_review = self.client.post(
            f"/api/v1/admin/refunds/{rf_id}/review",
            headers=self._auth(admin_token),
            json={"approve": True, "note": "Approved refund"},
        )
        self.assertEqual(rf_review.status_code, 200)
        self.assertEqual(rf_review.json()["status"], "completed")

    def test_04_underpaid_exit_exited_unpaid_settlement_and_durable_mqtt_outbox(self) -> None:
        ctx = self._setup_actors_and_lot()
        admin_token = str(ctx["admin_token"])
        op_token = str(ctx["op_token"])
        user_token = str(ctx["user_token"])

        barrier = self.client.post(
            "/api/v1/admin/devices",
            headers=self._auth(admin_token),
            json={
                "device_code": "GATE-BOTH-01",
                "name": "Main Barrier",
                "device_type": "barrier",
                "zone_id": ctx["zone_id"],
                "lane_direction": "both",
            },
        ).json()

        # Check-in at 08:00, exit without full payment at 11:30 (210 min = 20k + 2*15k = 50k) -> exited_unpaid
        t_in = datetime(2026, 7, 2, 8, 0, 0, tzinfo=timezone.utc)
        in_evt = self.client.post(
            "/api/v1/gates/events",
            headers=self._auth(op_token),
            json={
                "device_id": barrier["id"],
                "device_event_id": "U-IN-01",
                "lane_direction": "in",
                "event_type": "vehicle_passed_confirmed",
                "sensor_confirmed": 1,
                "vehicle_id": ctx["vehicle_id"],
                "slot_id": ctx["slot_id"],
                "occurred_at": t_in.isoformat(),
            },
        ).json()
        sid = in_evt["session_id"]

        out_evt = self.client.post(
            "/api/v1/gates/events",
            headers=self._auth(op_token),
            json={
                "device_id": barrier["id"],
                "device_event_id": "U-OUT-01",
                "lane_direction": "out",
                "event_type": "vehicle_passed_confirmed",
                "sensor_confirmed": 1,
                "session_id": sid,
                "occurred_at": (t_in + timedelta(minutes=210)).isoformat(),
            },
        ).json()
        self.assertEqual(out_evt["session_id"], sid)
        sess = self.client.get("/api/v1/sessions/me", headers=self._auth(user_token)).json()[0]
        self.assertEqual(sess["status"], "exited_unpaid")
        self.assertEqual(sess["final_fee_vnd"], 50000)

        # Operator override logged for exited_unpaid
        ovr_sess = self.client.post(
            f"/api/v1/gates/sessions/{sid}/exited-unpaid-override",
            headers=self._auth(op_token),
            json={"reason": "VIP emergency gate release"},
        )
        self.assertEqual(ovr_sess.status_code, 200)

        # Settle owed exited_unpaid balance via Mock Payment
        mock_pay = self.client.post(
            f"/api/v1/sessions/{sid}/payments",
            headers=self._auth(user_token),
            json={"method": "mock"},
        )
        self.assertEqual(mock_pay.status_code, 201, mock_pay.text)
        self.assertEqual(mock_pay.json()["method"], "manual")
        self.assertEqual(mock_pay.json()["amount_vnd"], 50000)
        self.client.post(
            "/api/v1/payments/webhook/mock_payment",
            json={
                "provider_tx_id": "MOCK-TX-1",
                "idempotency_key": "IDEMP-MOCK-1",
                "payment_code": mock_pay.json()["payment_code"],
                "amount_vnd": 50000,
                "status": "success",
            },
        )
        sess_settled = self.client.get("/api/v1/sessions/me", headers=self._auth(user_token)).json()[0]
        self.assertEqual(sess_settled["status"], "completed")

        # Durable MQTT Outbox across restart + retry + ACK
        ovr_gate = self.client.post(
            "/api/v1/gates/manual-override",
            headers=self._auth(op_token),
            json={"device_id": barrier["id"], "lane_direction": "out", "reason": "Manual test open"},
        )
        self.assertEqual(ovr_gate.status_code, 200)

        # Simulate backend restart before dispatching outbox
        self.engine.dispose()
        self.engine = create_sqlite_engine(f"sqlite+pysqlite:///{self.db_path.as_posix()}")
        bootstrap_sqlite_wal(self.engine)
        self.SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

        published: list[tuple[str, str]] = []
        t_pub = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)
        stats1 = MqttOutboxWorker().dispatch_pending(
            self.SessionFactory,
            lambda topic, payload: published.append((topic, payload)),
            now=t_pub,
            ack_timeout_seconds=3,
        )
        self.assertEqual(stats1["sent"], 1)
        cmd_id = json.loads(published[0][1])["command_id"]

        # Simulate ACK timeout after 5 seconds -> retries once
        stats2 = MqttOutboxWorker().dispatch_pending(
            self.SessionFactory,
            lambda topic, payload: published.append((topic, payload)),
            now=t_pub + timedelta(seconds=5),
            ack_timeout_seconds=3,
        )
        self.assertEqual(stats2["sent"], 1)
        self.assertEqual(len(published), 2)

        # Receive ACK via API (idempotent)
        ack1 = self.client.post(
            "/api/v1/gates/mqtt/ack",
            headers=self._auth(op_token),
            json={"command_id": cmd_id},
        )
        self.assertEqual(ack1.status_code, 200)
        self.assertEqual(ack1.json()["status"], "acked")
        self.assertEqual(ack1.json()["retry_count"], 1)


if __name__ == "__main__":
    unittest.main()
