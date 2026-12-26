"""Phase 4 tests: Admin RBAC, live KPI overview, detailed users, UTF-8 BOM CSV/ZIP exports, incidents resolve & backup."""

from collections.abc import Generator
import csv
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import BACKEND_ROOT, get_settings
from app.core.database import bootstrap_sqlite_wal, create_sqlite_engine, get_db
from app.core.storage import DEFAULT_STORAGE_ROOT
from app.main import app
from app.models.parking import ParkingSlot

SCRIPTS_DIR = BACKEND_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from seed_demo import seed_demo_data  # noqa: E402


class Phase4AdminReportsTestCase(unittest.TestCase):
    """Verify Phase 4 Admin governance, self-protection, CSV/ZIP exports directly from SQLite, and online backup."""

    TEST_JWT_SECRET = "test-phase4-admin-reports-ephemeral-signing-key-32b!"

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_phase4.db"
        self.created_backup_files: list[Path] = []
        self._saved_env = {
            key: os.environ.get(key)
            for key in ("SQLITE_DB_PATH", "JWT_SECRET_KEY", "ENVIRONMENT")
        }

        os.environ["SQLITE_DB_PATH"] = str(self.db_path)
        os.environ["JWT_SECRET_KEY"] = self.TEST_JWT_SECRET
        os.environ["ENVIRONMENT"] = "development"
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

        for p in self.created_backup_files:
            p.unlink(missing_ok=True)

        for key, prev_val in self._saved_env.items():
            if prev_val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev_val

        get_settings.cache_clear()
        self.tmpdir.cleanup()

    def _login(self, phone: str, password: str = "DemoPass@123") -> tuple[dict[str, str], int]:
        resp = self.client.post("/api/v1/auth/login", json={"phone": phone, "password": password})
        self.assertEqual(resp.status_code, 200, resp.text)
        data = resp.json()
        return {"Authorization": f"Bearer {data['access_token']}"}, int(data["account"]["id"])

    def test_01_admin_rbac_forbids_user_and_operator_on_exports_backup_and_incidents(self) -> None:
        user_hdr, _ = self._login("0900000003")
        op_hdr, _ = self._login("0900000002")

        admin_get_paths = [
            "/api/v1/admin/overview",
            "/api/v1/admin/users-detailed",
            "/api/v1/admin/bookings",
            "/api/v1/admin/incidents",
            "/api/v1/admin/backups",
            "/api/v1/admin/exports/users.csv",
            "/api/v1/admin/exports/sessions.csv",
            "/api/v1/admin/exports/all.zip",
        ]
        for hdr in (user_hdr, op_hdr):
            for path in admin_get_paths:
                res = self.client.get(path, headers=hdr)
                self.assertEqual(res.status_code, 403, f"Expected 403 for {path}, got {res.status_code}")

            r_bak = self.client.post("/api/v1/admin/backup", headers=hdr)
            self.assertEqual(r_bak.status_code, 403)

            r_res = self.client.patch(
                "/api/v1/admin/incidents/INC-DUMMY/resolve",
                headers=hdr,
                json={"resolution_note": "Trying to resolve without admin"},
            )
            self.assertEqual(r_res.status_code, 403)

    def test_02_admin_exports_all_7_csv_utf8_bom_and_zip_bundle(self) -> None:
        admin_hdr, _ = self._login("0900000001")
        op_hdr, _ = self._login("0900000002")
        user_hdr, _ = self._login("0900000003")

        # Generate real SQLite activity (entry -> exit QR -> webhook payment -> incident)
        r_in = self.client.post(
            "/api/v1/gates/verify-entry",
            headers=op_hdr,
            json={"plate_number": "51A-123.45", "vehicle_type": "car", "source_mode": "simulator"},
        )
        self.assertEqual(r_in.status_code, 201, r_in.text)
        sess_id = r_in.json()["session_id"]

        r_pay = self.client.post(
            f"/api/v1/sessions/{sess_id}/payments",
            headers=user_hdr,
            json={"method": "qr_bank"},
        )
        self.assertEqual(r_pay.status_code, 201, r_pay.text)

        r_inc = self.client.post(
            "/api/v1/gates/incidents",
            headers=op_hdr,
            json={
                "title": "Su co test bao cao CSV",
                "description": "Kiem tra xuat bao cao CSV va ZIP cho quan tri vien.",
                "lane_direction": "in",
                "severity": "medium",
                "plate_number": "51A-123.45",
            },
        )
        self.assertEqual(r_inc.status_code, 201, r_inc.text)

        datasets = ("users", "sessions", "payments", "bookings", "gate-events", "audit-logs", "incidents")
        for ds in datasets:
            r_csv = self.client.get(f"/api/v1/admin/exports/{ds}.csv", headers=admin_hdr)
            self.assertEqual(r_csv.status_code, 200, f"{ds}: {r_csv.text}")
            self.assertTrue(r_csv.content.startswith(b"\xef\xbb\xbf"), f"{ds} CSV missing UTF-8 BOM")
            rows = list(csv.reader(io.StringIO(r_csv.content.decode("utf-8-sig"))))
            self.assertGreaterEqual(len(rows), 1, f"{ds} CSV missing header")
            if ds in ("users", "sessions", "payments", "gate-events", "audit-logs", "incidents"):
                self.assertGreaterEqual(len(rows), 2, f"{ds} CSV expected at least 1 data row")

        # Unknown dataset returns 400
        r_bad = self.client.get("/api/v1/admin/exports/unknown_table.csv", headers=admin_hdr)
        self.assertEqual(r_bad.status_code, 400)

        # Combined ZIP bundle contains all 7 CSVs + SUMMARY.txt
        r_zip = self.client.get("/api/v1/admin/exports/all.zip", headers=admin_hdr)
        self.assertEqual(r_zip.status_code, 200)
        self.assertEqual(r_zip.headers["content-type"], "application/zip")
        with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
            names = set(zf.namelist())
            expected = {
                "smart_parking_users.csv",
                "smart_parking_sessions.csv",
                "smart_parking_payments.csv",
                "smart_parking_bookings.csv",
                "smart_parking_gate_events.csv",
                "smart_parking_audit_logs.csv",
                "smart_parking_incidents.csv",
                "SUMMARY.txt",
            }
            self.assertTrue(expected.issubset(names), f"Missing zip files: {expected - names}")
            self.assertIn("51A-123.45", zf.read("smart_parking_sessions.csv").decode("utf-8-sig"))

    def test_03_admin_overview_detailed_users_self_protection_slot_status_and_incident_resolve(self) -> None:
        admin_hdr, admin_id = self._login("0900000001")
        op_hdr, _ = self._login("0900000002")

        # Self-protection: Admin cannot lock or delete currently logged-in Admin account
        r_self = self.client.patch(
            f"/api/v1/admin/users/{admin_id}/status",
            headers=admin_hdr,
            json={"status": "locked", "reason": "Self lock attempt"},
        )
        self.assertEqual(r_self.status_code, 409)
        self.assertEqual(r_self.json()["code"], "CANNOT_LOCK_SELF_ADMIN")

        # Detailed users includes vehicle & face verification state
        r_users = self.client.get("/api/v1/admin/users-detailed", headers=admin_hdr)
        self.assertEqual(r_users.status_code, 200, r_users.text)
        demo_user = next(u for u in r_users.json() if u["phone"] == "0900000003")
        self.assertEqual(demo_user["vehicle_plate"], "51A-123.45")
        self.assertFalse(demo_user["face_verified"])

        # Slot status toggle available -> maintenance -> available
        with self.SessionFactory() as db:
            slot = db.scalar(select(ParkingSlot).where(ParkingSlot.code == "A01"))
            assert slot is not None
            slot_id = slot.id

        r_maint = self.client.patch(
            f"/api/v1/admin/parking/slots/{slot_id}/status",
            headers=admin_hdr,
            json={"status": "maintenance", "reason": "Bao tri son vach ke o A01"},
        )
        self.assertEqual(r_maint.status_code, 200, r_maint.text)
        self.assertEqual(r_maint.json()["status"], "maintenance")

        r_avail = self.client.patch(
            f"/api/v1/admin/parking/slots/{slot_id}/status",
            headers=admin_hdr,
            json={"status": "available", "reason": "Hoan tat bao tri o A01"},
        )
        self.assertEqual(r_avail.status_code, 200, r_avail.text)
        self.assertEqual(r_avail.json()["status"], "available")

        # Operator reports incident -> Admin resolves it
        r_inc = self.client.post(
            "/api/v1/gates/incidents",
            headers=op_hdr,
            json={
                "title": "Cam bien vong tu cham",
                "description": "Can kiem tra lai cam bien cong ra.",
                "lane_direction": "out",
                "severity": "high",
            },
        )
        self.assertEqual(r_inc.status_code, 201, r_inc.text)
        code = r_inc.json()["incident_code"]

        r_ov1 = self.client.get("/api/v1/admin/overview", headers=admin_hdr)
        self.assertEqual(r_ov1.status_code, 200, r_ov1.text)
        self.assertGreaterEqual(r_ov1.json()["open_incidents_count"], 1)

        r_res = self.client.patch(
            f"/api/v1/admin/incidents/{code}/resolve",
            headers=admin_hdr,
            json={"resolution_note": "Da khoi dong lai bo cam bien va kiem tra thanh cong"},
        )
        self.assertEqual(r_res.status_code, 200, r_res.text)
        self.assertEqual(r_res.json()["status"], "resolved")

        r_ov2 = self.client.get("/api/v1/admin/overview", headers=admin_hdr)
        self.assertEqual(r_ov2.json()["open_incidents_count"], 0)

    def test_04_admin_online_sqlite_backup_creates_verified_backup_file(self) -> None:
        admin_hdr, _ = self._login("0900000001")

        r_bak = self.client.post("/api/v1/admin/backup", headers=admin_hdr)
        self.assertEqual(r_bak.status_code, 201, r_bak.text)
        bak_data = r_bak.json()
        self.assertTrue(bak_data["integrity_ok"])
        self.assertGreater(bak_data["size_bytes"], 0)

        bak_file = DEFAULT_STORAGE_ROOT / "backups" / bak_data["filename"]
        self.created_backup_files.append(bak_file)
        self.assertTrue(bak_file.exists())

        r_list = self.client.get("/api/v1/admin/backups", headers=admin_hdr)
        self.assertEqual(r_list.status_code, 200, r_list.text)
        self.assertTrue(any(item["filename"] == bak_data["filename"] for item in r_list.json()))


if __name__ == "__main__":
    unittest.main()
