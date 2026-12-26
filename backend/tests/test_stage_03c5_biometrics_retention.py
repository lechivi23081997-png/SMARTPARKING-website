"""Stage 03C.5 tests for Biometrics Consent (append-only) and File Retention / Deletion Worker."""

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
from app.models.biometrics import FaceConsent, FaceProfile, FileDeletionQueue
from app.models.devices import Device, GateEvent
from app.models.operations import ParkingSession
from app.models.parking import ParkingSlot, ParkingZone
from app.models.pricing import PricingConfig
from app.models.system import AuditLog, Notification
from app.models.vehicles import Vehicle
from app.services.face_biometric_service import FaceBiometricService
from app.services.file_retention_service import FileRetentionService
from app.workers.file_deletion_worker import FileDeletionWorker


class Stage03C5BiometricsRetentionTestCase(unittest.TestCase):
    """Verify consent lifecycle, embedding revocation, 7-day retention queue, and failed deletion alerts."""

    TEST_JWT_SECRET = "test-stage-03c5-ephemeral-signing-key-32bytes!"

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_stage_03c5.db"
        self.storage_root = Path(self.tmpdir.name) / "storage"
        self.storage_root.mkdir(parents=True, exist_ok=True)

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
    def _auth(token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def _create_admin(self, phone: str = "0999333000") -> tuple[int, str]:
        with self.SessionFactory() as db:
            with begin_immediate(db):
                role_admin = db.query(Role).filter_by(code="admin").one()
                acc = Account(
                    role_id=role_admin.id,
                    phone=phone,
                    password_hash=hash_password("AdminPass!123"),
                    status="active",
                )
                db.add(acc)
                db.flush()
                db.add(UserProfile(account_id=acc.id, full_name="Admin 03C5"))
                db.flush()
                admin_id = acc.id
        token = self.client.post(
            "/api/v1/auth/login",
            json={"phone": phone, "password": "AdminPass!123"},
        ).json()["access_token"]
        return admin_id, token

    def _register_user(self, phone: str = "0911333001") -> tuple[int, str]:
        reg = self.client.post(
            "/api/v1/auth/register",
            json={"phone": phone, "password": "UserPass!123", "full_name": "Face User"},
        )
        self.assertEqual(reg.status_code, 201, reg.text)
        return reg.json()["account"]["id"], reg.json()["access_token"]

    def test_01_biometric_consent_grant_register_withdraw_and_deletion(self) -> None:
        _admin_id, admin_token = self._create_admin()
        user_id, user_token = self._register_user()

        # Cannot register face metadata without active consent -> 403
        no_consent = self.client.post(
            "/api/v1/biometrics/register",
            headers=self._auth(user_token),
            json={
                "embedding_file_path": "faces/u1/emb.enc",
                "embedding_sha256": "a" * 64,
                "encryption_key_id": "key-v1",
                "embedding_model_version": "arcface-r100-v1",
            },
        )
        self.assertEqual(no_consent.status_code, 403)
        self.assertEqual(no_consent.json()["code"], "FACE_CONSENT_REQUIRED")

        # Create physical temp files on disk to verify deletion worker removes them
        emb_file = self.storage_root / "faces" / "u1" / "emb.enc"
        sample_file = self.storage_root / "faces" / "u1" / "sample.jpg"
        emb_file.parent.mkdir(parents=True, exist_ok=True)
        emb_file.write_bytes(b"encrypted-vector")
        sample_file.write_bytes(b"sample-jpeg")

        # Grant consent -> 201
        grant = self.client.post(
            "/api/v1/biometrics/consent/grant",
            headers=self._auth(user_token),
            json={"consent_version": "v1.0", "purpose": "Smart parking gate face recognition"},
        )
        self.assertEqual(grant.status_code, 201, grant.text)
        self.assertEqual(grant.json()["action"], "granted")

        # Register face metadata -> 201
        reg_face = self.client.post(
            "/api/v1/biometrics/register",
            headers=self._auth(user_token),
            json={
                "embedding_file_path": "faces/u1/emb.enc",
                "embedding_sha256": "a" * 64,
                "encryption_key_id": "key-v1",
                "embedding_model_version": "arcface-r100-v1",
                "sample_image_path": "faces/u1/sample.jpg",
                "sample_image_sha256": "b" * 64,
            },
        )
        self.assertEqual(reg_face.status_code, 201, reg_face.text)
        self.assertEqual(reg_face.json()["status"], "active")

        status_ok = self.client.get("/api/v1/biometrics/me", headers=self._auth(user_token))
        self.assertEqual(status_ok.status_code, 200)
        self.assertTrue(status_ok.json()["has_active_consent"])

        # Admin cannot call user-only /biometrics/me -> 403
        self.assertEqual(
            self.client.get("/api/v1/biometrics/me", headers=self._auth(admin_token)).status_code,
            403,
        )

        with self.SessionFactory() as db:
            self.assertTrue(FaceBiometricService().can_use_face_embedding(db, user_id))

        # Withdraw consent -> appends 2nd ledger row, sets profile revoked, clears paths, queues deletions
        withdraw = self.client.post(
            "/api/v1/biometrics/consent/withdraw",
            headers=self._auth(user_token),
            json={"consent_version": "v1.0", "purpose": "User opted out"},
        )
        self.assertEqual(withdraw.status_code, 201, withdraw.text)
        self.assertEqual(withdraw.json()["action"], "withdrawn")

        with self.SessionFactory() as db:
            self.assertEqual(db.query(FaceConsent).filter_by(account_id=user_id).count(), 2)
            prof = db.query(FaceProfile).filter_by(account_id=user_id).one()
            self.assertEqual(prof.status, "revoked")
            self.assertIsNone(prof.embedding_file_path)
            self.assertFalse(FaceBiometricService().can_use_face_embedding(db, user_id))
            self.assertEqual(db.query(FileDeletionQueue).filter_by(status="pending").count(), 2)

        # Worker deletes physical files -> profile moves to 'deleted' with embedding_deleted_at set
        summary = FileDeletionWorker().run_once(
            self.SessionFactory,
            storage_root=self.storage_root,
        )
        self.assertEqual(summary["completed"], 2)
        self.assertFalse(emb_file.exists())
        self.assertFalse(sample_file.exists())

        with self.SessionFactory() as db:
            prof = db.query(FaceProfile).filter_by(account_id=user_id).one()
            self.assertEqual(prof.status, "deleted")
            self.assertIsNotNone(prof.embedding_deleted_at)

    def test_02_seven_day_image_retention_idempotent_cleanup_and_failed_admin_alert(self) -> None:
        admin_id, admin_token = self._create_admin()
        user_id, _user_token = self._register_user("0911333002")

        now_dt = datetime(2026, 8, 20, 12, 0, 0, tzinfo=timezone.utc)
        old_dt = now_dt - timedelta(days=8)
        recent_dt = now_dt - timedelta(days=2)

        # Seed expired (8d) and recent (2d) gate_events + parking_sessions with images
        entry_img = self.storage_root / "gates" / "old_entry.jpg"
        gate_img = self.storage_root / "gates" / "old_snap.jpg"
        recent_img = self.storage_root / "gates" / "recent_snap.jpg"
        entry_img.parent.mkdir(parents=True, exist_ok=True)
        entry_img.write_bytes(b"entry-img")
        gate_img.write_bytes(b"snap-img")
        recent_img.write_bytes(b"recent-img")
        # Intentionally leave "gates/already_missing_exit.jpg" absent from disk to verify idempotency.

        with self.SessionFactory() as db:
            with begin_immediate(db):
                zone = ParkingZone(code="Z1", name="Zone 1", vehicle_type="car", floor="1")
                db.add(zone)
                db.flush()
                slot = ParkingSlot(zone_id=zone.id, code="Z1-01")
                db.add(slot)
                db.flush()
                pricing = PricingConfig(
                    zone_id=zone.id,
                    vehicle_type="car",
                    name="Std",
                    base_minutes=60,
                    base_fee_vnd=15000,
                    extra_unit_minutes=60,
                    extra_unit_fee_vnd=10000,
                    effective_from=old_dt - timedelta(days=1),
                    created_by_account_id=admin_id,
                )
                db.add(pricing)
                db.flush()
                vehicle = Vehicle(
                    account_id=user_id,
                    plate_number="51A-777.00",
                    vehicle_type="car",
                    is_active=1,
                )
                db.add(vehicle)
                db.flush()
                device = Device(device_code="CAM-RET-1", name="Cam 1", device_type="camera")
                db.add(device)
                db.flush()

                sess = ParkingSession(
                    session_code="SES-RET-01",
                    vehicle_id=vehicle.id,
                    account_id=user_id,
                    slot_id=slot.id,
                    pricing_config_id=pricing.id,
                    snapshot_pricing_name="Std",
                    snapshot_base_minutes=60,
                    snapshot_base_fee_vnd=15000,
                    snapshot_extra_unit_minutes=60,
                    snapshot_extra_unit_fee_vnd=10000,
                    snapshot_pricing_json="{}",
                    entry_plate_number="51A-777.00",
                    entry_image_path="gates/old_entry.jpg",
                    exit_image_path="gates/already_missing_exit.jpg",
                    check_in_at=old_dt - timedelta(hours=2),
                    check_out_at=old_dt,
                    estimated_fee_vnd=15000,
                    final_fee_vnd=15000,
                    status="completed",
                )
                db.add(sess)
                db.flush()
                sess_id = sess.id

                ev_old = GateEvent(
                    device_id=device.id,
                    device_event_id="RET-OLD-1",
                    session_id=sess.id,
                    lane_direction="in",
                    event_type="plate_detected",
                    snapshot_image_path="gates/old_snap.jpg",
                    sensor_confirmed=0,
                    occurred_at=old_dt,
                )
                ev_recent = GateEvent(
                    device_id=device.id,
                    device_event_id="RET-REC-1",
                    session_id=sess.id,
                    lane_direction="out",
                    event_type="plate_detected",
                    snapshot_image_path="gates/recent_snap.jpg",
                    sensor_confirmed=0,
                    occurred_at=recent_dt,
                )
                db.add_all([ev_old, ev_recent])
                db.flush()
                ev_old_id = ev_old.id
                ev_recent_id = ev_recent.id

        summary = FileDeletionWorker().run_once(
            self.SessionFactory,
            storage_root=self.storage_root,
            now=now_dt,
        )
        self.assertEqual(summary["enqueued"], 3)
        self.assertEqual(summary["completed"], 3)
        self.assertFalse(entry_img.exists())
        self.assertFalse(gate_img.exists())
        self.assertTrue(recent_img.exists())

        # Historical DB rows are preserved, only expired image paths are cleared
        with self.SessionFactory() as db:
            sess_row = db.get(ParkingSession, sess_id)
            self.assertIsNotNone(sess_row)
            self.assertIsNone(sess_row.entry_image_path)
            self.assertIsNone(sess_row.exit_image_path)
            ev_old_row = db.get(GateEvent, ev_old_id)
            ev_recent_row = db.get(GateEvent, ev_recent_id)
            self.assertIsNotNone(ev_old_row)
            self.assertIsNone(ev_old_row.snapshot_image_path)
            self.assertEqual(ev_recent_row.snapshot_image_path, "gates/recent_snap.jpg")

        # Simulated persistent unlink error hitting max_retries -> failed + AuditLog + Admin Notification
        with self.SessionFactory() as db:
            with begin_immediate(db):
                failing_item = FileDeletionQueue(
                    entity_type="face_profile",
                    entity_id=999,
                    file_path="faces/locked_emb.enc",
                    reason="consent_withdrawn",
                    retry_count=4,
                    max_retries=5,
                    next_retry_at=now_dt - timedelta(seconds=10),
                )
                db.add(failing_item)

        def always_fail(_path: Path) -> None:
            raise PermissionError("Disk locked")

        fail_summary = FileRetentionService().process_pending_deletions(
            self.SessionFactory,
            storage_root=self.storage_root,
            now=now_dt,
            unlink_fn=always_fail,
        )
        self.assertEqual(fail_summary["failed"], 1)

        with self.SessionFactory() as db:
            self.assertEqual(
                db.query(AuditLog).filter_by(action="FILE_DELETION_FAILED").count(),
                1,
            )
            self.assertEqual(
                db.query(Notification)
                .filter_by(account_id=admin_id, category="system")
                .count(),
                1,
            )

        q_resp = self.client.get(
            "/api/v1/admin/deletion-queue?status=failed",
            headers=self._auth(admin_token),
        )
        self.assertEqual(q_resp.status_code, 200)
        self.assertEqual(len(q_resp.json()), 1)
        self.assertEqual(q_resp.json()[0]["file_path"], "faces/locked_emb.enc")


if __name__ == "__main__":
    unittest.main()
