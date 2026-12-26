"""Phase 1 upgrade tests: fixed Admin/Operator seed, role lock, 3-step User registration, single vehicle limit."""

import base64
from collections.abc import Generator
import os
from pathlib import Path
import tempfile
import unittest

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import BACKEND_ROOT, get_settings
from app.core.database import bootstrap_sqlite_wal, create_sqlite_engine, get_db
from app.core.storage import DEFAULT_STORAGE_ROOT, resolve_storage_path
from app.main import app
from app.models.accounts import Account
from app.models.vehicles import Vehicle
from app.services.staff_seed import ensure_fixed_staff_accounts

# Valid 1x1 transparent PNG encoded as base64 data URL (used to test webcam/upload face verification)
TINY_PNG_B64 = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)


class Phase1UpgradeTestCase(unittest.TestCase):
    """Verify Phase 1 backend rules: fixed staff seed, blocked role registration, 3-step signup, 1-vehicle limit."""

    TEST_JWT_SECRET = "test-phase1-upgrade-ephemeral-signing-key-32b!"

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_phase1.db"
        self.created_storage_files: list[Path] = []

        self._saved_env = {
            key: os.environ.get(key)
            for key in (
                "SQLITE_DB_PATH",
                "JWT_SECRET_KEY",
                "ENVIRONMENT",
                "AUTO_SEED_FIXED_ACCOUNTS",
                "DEFAULT_ADMIN_PHONE",
                "DEFAULT_ADMIN_PASSWORD",
                "DEFAULT_OPERATOR_PHONE",
                "DEFAULT_OPERATOR_PASSWORD",
            )
        }

        os.environ["SQLITE_DB_PATH"] = str(self.db_path)
        os.environ["JWT_SECRET_KEY"] = self.TEST_JWT_SECRET
        os.environ["ENVIRONMENT"] = "development"
        os.environ["AUTO_SEED_FIXED_ACCOUNTS"] = "true"
        os.environ["DEFAULT_ADMIN_PHONE"] = "0900000001"
        os.environ["DEFAULT_ADMIN_PASSWORD"] = "Admin@123456"
        os.environ["DEFAULT_OPERATOR_PHONE"] = "0900000002"
        os.environ["DEFAULT_OPERATOR_PASSWORD"] = "Operator@123456"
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

        for file_path in self.created_storage_files:
            file_path.unlink(missing_ok=True)

        for key, prev_val in self._saved_env.items():
            if prev_val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev_val

        get_settings.cache_clear()
        self.tmpdir.cleanup()

    def _track_face_files(self, face_profile_json: dict) -> None:
        for key in ("embedding_file_path", "sample_image_path"):
            rel = face_profile_json.get(key)
            if rel:
                self.created_storage_files.append(resolve_storage_path(rel, DEFAULT_STORAGE_ROOT))

    def test_01_fixed_admin_and_operator_seed_is_idempotent(self) -> None:
        first = ensure_fixed_staff_accounts(self.SessionFactory)
        self.assertEqual(first, {"admin": True, "operator": True})

        second = ensure_fixed_staff_accounts(self.SessionFactory)
        self.assertEqual(second, {"admin": False, "operator": False})

        r_admin = self.client.post(
            "/api/v1/auth/login",
            json={"phone": "0900000001", "password": "Admin@123456"},
        )
        self.assertEqual(r_admin.status_code, 200, r_admin.text)
        self.assertEqual(r_admin.json()["account"]["role"], "admin")

        r_op = self.client.post(
            "/api/v1/auth/login",
            json={"phone": "0900000002", "password": "Operator@123456"},
        )
        self.assertEqual(r_op.status_code, 200, r_op.text)
        self.assertEqual(r_op.json()["account"]["role"], "operator")

    def test_02_public_registration_blocks_admin_and_operator_roles(self) -> None:
        for forbidden_role in ("admin", "operator", "ADMIN", "Operator"):
            r1 = self.client.post(
                "/api/v1/auth/register",
                json={
                    "phone": "0911222333",
                    "password": "UserPass@123",
                    "full_name": "Attempt Privilege Escalation",
                    "role": forbidden_role,
                },
            )
            self.assertEqual(r1.status_code, 403, r1.text)
            self.assertEqual(r1.json()["code"], "ROLE_REGISTRATION_FORBIDDEN")

            r2 = self.client.post(
                "/api/v1/auth/register-complete",
                json={
                    "phone": "0911222333",
                    "password": "UserPass@123",
                    "full_name": "Attempt Escalation 3Step",
                    "role": forbidden_role,
                    "plate_number": "51A-999.01",
                    "vehicle_type": "car",
                    "face_consent_accepted": True,
                    "face_image_base64": TINY_PNG_B64,
                    "capture_source": "webcam",
                },
            )
            self.assertEqual(r2.status_code, 403, r2.text)
            self.assertEqual(r2.json()["code"], "ROLE_REGISTRATION_FORBIDDEN")

        with self.SessionFactory() as db:
            self.assertEqual(db.scalar(select(func.count(Account.id))), 0)

    def test_03_three_step_user_registration_with_vehicle_and_biometrics_and_one_vehicle_limit(self) -> None:
        # Step 3 validation failure (invalid non-image base64) rolls back atomically with 0 orphaned accounts
        bad_img = base64.b64encode(b"not-a-real-image-file-bytes-1234567890").decode("ascii")
        r_bad = self.client.post(
            "/api/v1/auth/register-complete",
            json={
                "phone": "0922333444",
                "password": "UserPass@123",
                "full_name": "Nguyen Van Invalid",
                "email": "invalid@example.com",
                "plate_number": "51H-111.22",
                "vehicle_type": "car",
                "face_consent_accepted": True,
                "face_image_base64": bad_img,
                "capture_source": "upload",
            },
        )
        self.assertEqual(r_bad.status_code, 400, r_bad.text)
        self.assertEqual(r_bad.json()["code"], "INVALID_FACE_IMAGE")
        with self.SessionFactory() as db:
            self.assertEqual(db.scalar(select(func.count(Account.id))), 0)
            self.assertEqual(db.scalar(select(func.count(Vehicle.id))), 0)

        # Missing consent -> 400 and atomic rollback
        r_no_consent = self.client.post(
            "/api/v1/auth/register-complete",
            json={
                "phone": "0922333444",
                "password": "UserPass@123",
                "full_name": "Nguyen Van NoConsent",
                "plate_number": "51H-111.22",
                "vehicle_type": "car",
                "face_consent_accepted": False,
                "face_image_base64": TINY_PNG_B64,
                "capture_source": "webcam",
            },
        )
        self.assertEqual(r_no_consent.status_code, 400, r_no_consent.text)
        self.assertEqual(r_no_consent.json()["code"], "FACE_CONSENT_REQUIRED")

        # Complete valid 3-step registration -> 201 Created
        r_ok = self.client.post(
            "/api/v1/auth/register-complete",
            json={
                "phone": "0922333444",
                "password": "UserPass@123",
                "full_name": "Nguyen Van Ba Buoc",
                "email": "babuoc@example.com",
                "plate_number": "51H-888.99",
                "vehicle_type": "car",
                "brand": "Mazda",
                "model": "CX-5",
                "face_consent_accepted": True,
                "face_image_base64": TINY_PNG_B64,
                "capture_source": "webcam",
            },
        )
        self.assertEqual(r_ok.status_code, 201, r_ok.text)
        body = r_ok.json()
        self.assertEqual(body["account"]["role"], "user")
        self.assertEqual(body["vehicle"]["plate_number"], "51H-888.99")
        self.assertEqual(body["face_profile"]["status"], "active")
        self._track_face_files(body["face_profile"])

        # Verify stored face files actually exist on disk
        for path in self.created_storage_files:
            self.assertTrue(path.exists(), f"Missing biometric file: {path}")

        user_hdr = {"Authorization": f"Bearer {body['access_token']}"}

        # Verify biometrics status endpoint reports active consent + active profile
        r_bio = self.client.get("/api/v1/biometrics/me", headers=user_hdr)
        self.assertEqual(r_bio.status_code, 200, r_bio.text)
        self.assertTrue(r_bio.json()["has_active_consent"])
        self.assertEqual(r_bio.json()["profile"]["status"], "active")

        # Verify User CANNOT register a 2nd vehicle (HTTP 409 USER_VEHICLE_LIMIT_REACHED)
        r_second_veh = self.client.post(
            "/api/v1/vehicles",
            headers=user_hdr,
            json={
                "plate_number": "59X1-222.33",
                "vehicle_type": "motorbike",
                "brand": "Honda",
                "model": "SH",
            },
        )
        self.assertEqual(r_second_veh.status_code, 409, r_second_veh.text)
        self.assertEqual(r_second_veh.json()["code"], "USER_VEHICLE_LIMIT_REACHED")

        # Re-uploading a face photo via /api/v1/biometrics/upload-face also succeeds
        r_reupload = self.client.post(
            "/api/v1/biometrics/upload-face",
            headers=user_hdr,
            json={"face_image_base64": TINY_PNG_B64, "capture_source": "upload"},
        )
        self.assertEqual(r_reupload.status_code, 201, r_reupload.text)
        self._track_face_files(r_reupload.json())


if __name__ == "__main__":
    unittest.main()
