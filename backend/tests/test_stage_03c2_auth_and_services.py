"""Stage 03C.2 unit, service, migration 0002, RBAC, and FastAPI TestClient integration tests."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import tempfile
import unittest

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import jwt
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import BACKEND_ROOT, get_settings
from app.core.database import begin_immediate, bootstrap_sqlite_wal, create_sqlite_engine, get_db
from app.core.exceptions import UnauthorizedError
from app.core.security import create_access_token, decode_access_token, hash_password, verify_password
from app.main import app
from app.models.accounts import Account, Role, UserProfile
from app.models.vehicles import Vehicle
from app.services.auth_service import AuthService
from app.services.notification_service import NotificationService


class Stage03C2AuthAndServicesTestCase(unittest.TestCase):
    """End-to-end verification of Core Foundation, Auth, RBAC, Vehicles, and 0002 migration."""

    TEST_JWT_SECRET = "test-stage-03c2-ephemeral-signing-key-32bytes!"

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_stage_03c2.db"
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

    def _create_seeded_admin(self, phone: str = "0999000111", password: str = "AdminPass!123") -> tuple[int, str]:
        """Insert an Admin account directly in DB without hardcoding a default Admin in app code."""
        with self.SessionFactory() as db:
            with begin_immediate(db):
                admin_role = db.query(Role).filter_by(code="admin").one()
                admin_acc = Account(
                    role_id=admin_role.id,
                    phone=phone,
                    email="admin@smartparking.local",
                    password_hash=hash_password(password),
                    status="active",
                )
                db.add(admin_acc)
                db.flush()
                db.add(UserProfile(account_id=admin_acc.id, full_name="System Admin"))
                db.flush()
                admin_id = admin_acc.id

        login_resp = self.client.post("/api/v1/auth/login", json={"phone": phone, "password": password})
        self.assertEqual(login_resp.status_code, 200, login_resp.text)
        return admin_id, login_resp.json()["access_token"]

    def _register_user(self, phone: str, password: str = "UserPass!123", full_name: str = "Nguyen Van A") -> tuple[int, str]:
        resp = self.client.post(
            "/api/v1/auth/register",
            json={"phone": phone, "password": password, "full_name": full_name},
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        data = resp.json()
        return data["account"]["id"], data["access_token"]

    @staticmethod
    def _auth_headers(token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def test_01_migration_0002_cycle_preserves_existing_data(self) -> None:
        with self.SessionFactory() as db:
            with begin_immediate(db):
                role_user = db.query(Role).filter_by(code="user").one()
                acc = Account(
                    role_id=role_user.id,
                    phone="0912345678",
                    password_hash=hash_password("Secret!123"),
                    status="active",
                )
                db.add(acc)
                db.flush()
                db.add(UserProfile(account_id=acc.id, full_name="Migration Keep"))

        self.engine.dispose()
        command.downgrade(self.alembic_cfg, "0001_initial_schema")

        eng_0001 = create_sqlite_engine(f"sqlite+pysqlite:///{self.db_path.as_posix()}")
        try:
            insp_0001 = inspect(eng_0001)
            tables_0001 = set(insp_0001.get_table_names()) - {"alembic_version"}
            self.assertNotIn("revoked_tokens", tables_0001)
            self.assertEqual(len(tables_0001), 23)
            account_cols_0001 = {col["name"] for col in insp_0001.get_columns("accounts")}
            self.assertNotIn("token_revoked_before", account_cols_0001)
            with eng_0001.connect() as conn:
                self.assertEqual(conn.execute(text("SELECT COUNT(*) FROM accounts")).scalar_one(), 1)
                self.assertEqual(conn.execute(text("SELECT COUNT(*) FROM user_profiles")).scalar_one(), 1)
        finally:
            eng_0001.dispose()

        command.upgrade(self.alembic_cfg, "head")
        self.engine = create_sqlite_engine(f"sqlite+pysqlite:///{self.db_path.as_posix()}")
        bootstrap_sqlite_wal(self.engine)
        self.SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

        insp_head = inspect(self.engine)
        self.assertIn("revoked_tokens", insp_head.get_table_names())
        account_cols_head = {col["name"] for col in insp_head.get_columns("accounts")}
        self.assertIn("token_revoked_before", account_cols_head)
        with self.SessionFactory() as db:
            self.assertEqual(db.query(Account).filter_by(phone="0912345678").count(), 1)

    def test_02_security_argon2id_and_jwt_24h_validation(self) -> None:
        hashed = hash_password("StrongPass!2026")
        self.assertTrue(hashed.startswith("$argon2id$"))
        self.assertTrue(verify_password(hashed, "StrongPass!2026"))
        self.assertFalse(verify_password(hashed, "WrongPass"))
        self.assertFalse(verify_password("not-a-valid-hash", "StrongPass!2026"))

        token, jti, exp_dt = create_access_token(42, "user")
        payload = decode_access_token(token)
        self.assertEqual(payload["sub"], "42")
        self.assertEqual(payload["role"], "user")
        self.assertEqual(payload["jti"], jti)
        self.assertEqual(payload["exp"] - payload["iat"], 86400)
        self.assertEqual(payload["exp"], int(exp_dt.timestamp()))

        # Expired token is rejected cleanly.
        old_iat = datetime.now(timezone.utc) - timedelta(hours=25)
        expired_token, _jti2, _exp2 = create_access_token(42, "user", issued_at=old_iat)
        with self.assertRaises(UnauthorizedError) as ctx_exp:
            decode_access_token(expired_token)
        self.assertEqual(ctx_exp.exception.code, "TOKEN_EXPIRED")

        # Tampered token is rejected cleanly.
        tampered = jwt.encode(
            {"sub": "42", "role": "admin", "jti": "fake", "iat": 1, "exp": 9999999999},
            "wrong-secret-key-must-be-at-least-32-bytes",
            algorithm="HS256",
        )
        with self.assertRaises(UnauthorizedError) as ctx_bad:
            decode_access_token(tampered)
        self.assertEqual(ctx_bad.exception.code, "INVALID_TOKEN")

    def test_03_auth_flows_and_durable_token_revocation_across_restart(self) -> None:
        uid, token1 = self._register_user("0901000001", "Pass!1234", "Tran Thi B")

        # Duplicate registration blocked (409).
        dup_resp = self.client.post(
            "/api/v1/auth/register",
            json={"phone": "0901000001", "password": "Pass!1234", "full_name": "Duplicate"},
        )
        self.assertEqual(dup_resp.status_code, 409)

        # Wrong password login fails (401).
        bad_login = self.client.post(
            "/api/v1/auth/login",
            json={"phone": "0901000001", "password": "WrongPassword"},
        )
        self.assertEqual(bad_login.status_code, 401)

        # Logout revokes jti durably in SQLite.
        logout_resp = self.client.post("/api/v1/auth/logout", headers=self._auth_headers(token1))
        self.assertEqual(logout_resp.status_code, 200)

        # Simulate backend restart by disposing engine and creating a fresh SessionFactory.
        self.engine.dispose()
        self.engine = create_sqlite_engine(f"sqlite+pysqlite:///{self.db_path.as_posix()}")
        bootstrap_sqlite_wal(self.engine)
        self.SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

        revoked_me = self.client.get("/api/v1/users/me", headers=self._auth_headers(token1))
        self.assertEqual(revoked_me.status_code, 401)
        self.assertEqual(revoked_me.json()["code"], "TOKEN_REVOKED")

        # Login again -> change password -> old token invalidated via token_revoked_before -> new login works.
        login2 = self.client.post(
            "/api/v1/auth/login",
            json={"phone": "0901000001", "password": "Pass!1234"},
        )
        self.assertEqual(login2.status_code, 200)
        self.assertNotIn("refresh_token", login2.json())
        self.assertEqual(login2.json()["expires_in"], 86400)
        token2 = login2.json()["access_token"]

        pw_resp = self.client.post(
            "/api/v1/users/me/password",
            headers=self._auth_headers(token2),
            json={"current_password": "Pass!1234", "new_password": "NewPass!5678"},
        )
        self.assertEqual(pw_resp.status_code, 200)

        # Old token2 rejected after restart simulation.
        self.engine.dispose()
        self.engine = create_sqlite_engine(f"sqlite+pysqlite:///{self.db_path.as_posix()}")
        self.SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

        stale_resp = self.client.get("/api/v1/users/me", headers=self._auth_headers(token2))
        self.assertEqual(stale_resp.status_code, 401)

        login3 = self.client.post(
            "/api/v1/auth/login",
            json={"phone": "0901000001", "password": "NewPass!5678"},
        )
        self.assertEqual(login3.status_code, 200)
        token3 = login3.json()["access_token"]
        me_ok = self.client.get("/api/v1/users/me", headers=self._auth_headers(token3))
        self.assertEqual(me_ok.status_code, 200, me_ok.text)

        # Admin reset password and lock account durably revoke active tokens.
        _admin_id, admin_token = self._create_seeded_admin()
        reset_resp = self.client.post(
            f"/api/v1/admin/users/{uid}/reset-password",
            headers=self._auth_headers(admin_token),
            json={"new_password": "AdminReset!999", "reason": "User lost phone"},
        )
        self.assertEqual(reset_resp.status_code, 200)
        self.assertEqual(
            self.client.get("/api/v1/users/me", headers=self._auth_headers(token3)).status_code,
            401,
        )

        login4 = self.client.post(
            "/api/v1/auth/login",
            json={"phone": "0901000001", "password": "AdminReset!999"},
        )
        self.assertEqual(login4.status_code, 200)
        token4 = login4.json()["access_token"]

        lock_resp = self.client.patch(
            f"/api/v1/admin/users/{uid}/status",
            headers=self._auth_headers(admin_token),
            json={"status": "locked", "reason": "Suspicious activity"},
        )
        self.assertEqual(lock_resp.status_code, 200)
        self.assertEqual(lock_resp.json()["status"], "locked")
        self.assertEqual(
            self.client.get("/api/v1/users/me", headers=self._auth_headers(token4)).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/login",
                json={"phone": "0901000001", "password": "AdminReset!999"},
            ).status_code,
            403,
        )

    def test_04_profile_and_notifications_isolation(self) -> None:
        u1_id, u1_token = self._register_user("0902000001", full_name="User One")
        _u2_id, u2_token = self._register_user("0902000002", full_name="User Two")

        patch_resp = self.client.patch(
            "/api/v1/users/me",
            headers=self._auth_headers(u1_token),
            json={"full_name": "User One Updated", "address": "123 Le Loi"},
        )
        self.assertEqual(patch_resp.status_code, 200)
        self.assertEqual(patch_resp.json()["full_name"], "User One Updated")
        self.assertEqual(patch_resp.json()["address"], "123 Le Loi")

        with self.SessionFactory() as db:
            with begin_immediate(db):
                notif = NotificationService().notify(
                    db,
                    account_id=u1_id,
                    category="system",
                    title="Welcome",
                    message="Profile updated",
                )
                notif_id = notif.id

        list_u1 = self.client.get("/api/v1/notifications", headers=self._auth_headers(u1_token))
        self.assertEqual(list_u1.status_code, 200)
        self.assertEqual(len(list_u1.json()), 1)

        # User 2 cannot read/mark User 1's notification.
        list_u2 = self.client.get("/api/v1/notifications", headers=self._auth_headers(u2_token))
        self.assertEqual(list_u2.status_code, 200)
        self.assertEqual(list_u2.json(), [])
        forbid_mark = self.client.patch(
            f"/api/v1/notifications/{notif_id}/read",
            headers=self._auth_headers(u2_token),
        )
        self.assertEqual(forbid_mark.status_code, 403)

        ok_mark = self.client.patch(
            f"/api/v1/notifications/{notif_id}/read",
            headers=self._auth_headers(u1_token),
        )
        self.assertEqual(ok_mark.status_code, 200)
        self.assertEqual(ok_mark.json()["is_read"], 1)
        self.assertIsNotNone(ok_mark.json()["read_at"])

    def test_05_vehicles_walkin_claim_and_plate_change_workflows(self) -> None:
        u1_id, u1_token = self._register_user("0903000001", full_name="Owner One")
        u2_id, u2_token = self._register_user("0903000002", full_name="Owner Two")
        _admin_id, admin_token = self._create_seeded_admin()

        # User 1 registers vehicle -> 201
        v1_resp = self.client.post(
            "/api/v1/vehicles",
            headers=self._auth_headers(u1_token),
            json={"plate_number": " 51a-123.45 ", "vehicle_type": "car", "brand": "Toyota"},
        )
        self.assertEqual(v1_resp.status_code, 201, v1_resp.text)
        v1_id = v1_resp.json()["id"]
        self.assertEqual(v1_resp.json()["plate_number"], "51A-123.45")

        # User 1 cannot register a 2nd active vehicle -> 409
        v1_second = self.client.post(
            "/api/v1/vehicles",
            headers=self._auth_headers(u1_token),
            json={"plate_number": "51A-999.99", "vehicle_type": "car"},
        )
        self.assertEqual(v1_second.status_code, 409)
        self.assertEqual(v1_second.json()["code"], "USER_VEHICLE_LIMIT_REACHED")

        # User 2 cannot register same active plate -> 409
        dup_plate = self.client.post(
            "/api/v1/vehicles",
            headers=self._auth_headers(u2_token),
            json={"plate_number": "51A-123.45", "vehicle_type": "car"},
        )
        self.assertEqual(dup_plate.status_code, 409)
        self.assertEqual(dup_plate.json()["code"], "DUPLICATE_ACTIVE_PLATE")

        # Seed a walk-in vehicle (account_id IS NULL)
        with self.SessionFactory() as db:
            with begin_immediate(db):
                walkin_v = Vehicle(
                    account_id=None,
                    plate_number="51F-777.88",
                    vehicle_type="car",
                    is_active=1,
                )
                db.add(walkin_v)
                db.flush()
                walkin_id = walkin_v.id

        # User 2 self-registering walk-in plate is blocked -> Admin claim required
        self_claim = self.client.post(
            "/api/v1/vehicles",
            headers=self._auth_headers(u2_token),
            json={"plate_number": "51F-777.88", "vehicle_type": "car"},
        )
        self.assertEqual(self_claim.status_code, 409)
        self.assertEqual(self_claim.json()["code"], "WALKIN_VEHICLE_CLAIM_REQUIRED")

        # Admin claim fails if ownership_verified is False
        unverified_claim = self.client.post(
            "/api/v1/admin/vehicles/claim-walkin",
            headers=self._auth_headers(admin_token),
            json={
                "vehicle_id": walkin_id,
                "target_account_id": u2_id,
                "ownership_verified": False,
                "reason": "Missing vehicle registration papers",
            },
        )
        self.assertEqual(unverified_claim.status_code, 400)

        # Admin claim fails if target user (u1) already has an active vehicle
        conflict_claim = self.client.post(
            "/api/v1/admin/vehicles/claim-walkin",
            headers=self._auth_headers(admin_token),
            json={
                "vehicle_id": walkin_id,
                "target_account_id": u1_id,
                "ownership_verified": True,
                "reason": "Testing 1-active-vehicle cap",
            },
        )
        self.assertEqual(conflict_claim.status_code, 409)

        # Admin claim succeeds for u2 preserving original vehicle ID
        ok_claim = self.client.post(
            "/api/v1/admin/vehicles/claim-walkin",
            headers=self._auth_headers(admin_token),
            json={
                "vehicle_id": walkin_id,
                "target_account_id": u2_id,
                "ownership_verified": True,
                "reason": "Verified registration card at desk",
            },
        )
        self.assertEqual(ok_claim.status_code, 200, ok_claim.text)
        self.assertEqual(ok_claim.json()["id"], walkin_id)
        self.assertEqual(ok_claim.json()["account_id"], u2_id)

        # User 2 cannot request plate change on User 1's vehicle -> 403
        forbid_pc = self.client.post(
            "/api/v1/vehicles/plate-change-requests",
            headers=self._auth_headers(u2_token),
            json={
                "vehicle_id": v1_id,
                "new_plate_number": "51A-555.55",
                "new_vehicle_type": "car",
                "reason": "Hijack attempt",
            },
        )
        self.assertEqual(forbid_pc.status_code, 403)

        # User 1 creates plate change request -> 201
        pc_create = self.client.post(
            "/api/v1/vehicles/plate-change-requests",
            headers=self._auth_headers(u1_token),
            json={
                "vehicle_id": v1_id,
                "new_plate_number": "59X1-888.99",
                "new_vehicle_type": "motorbike",
                "reason": "Switched to motorbike",
            },
        )
        self.assertEqual(pc_create.status_code, 201, pc_create.text)
        pc_id = pc_create.json()["id"]

        # Admin lists and approves request -> vehicle updated, audit logged
        pending_list = self.client.get(
            "/api/v1/admin/plate-change-requests?status=pending",
            headers=self._auth_headers(admin_token),
        )
        self.assertEqual(pending_list.status_code, 200)
        self.assertEqual(len(pending_list.json()), 1)

        approve_resp = self.client.post(
            f"/api/v1/admin/plate-change-requests/{pc_id}/review",
            headers=self._auth_headers(admin_token),
            json={"decision": "approved", "review_note": "Documents verified"},
        )
        self.assertEqual(approve_resp.status_code, 200, approve_resp.text)
        self.assertEqual(approve_resp.json()["status"], "approved")

        v1_after = self.client.get("/api/v1/vehicles/me", headers=self._auth_headers(u1_token))
        self.assertEqual(v1_after.status_code, 200)
        self.assertEqual(v1_after.json()["plate_number"], "59X1-888.99")
        self.assertEqual(v1_after.json()["vehicle_type"], "motorbike")

        # Reject path: create second request for User 2 and reject it
        pc2_create = self.client.post(
            "/api/v1/vehicles/plate-change-requests",
            headers=self._auth_headers(u2_token),
            json={
                "vehicle_id": walkin_id,
                "new_plate_number": "51F-000.01",
                "new_vehicle_type": "car",
                "reason": "Typo correction",
            },
        )
        self.assertEqual(pc2_create.status_code, 201)
        pc2_id = pc2_create.json()["id"]

        reject_resp = self.client.post(
            f"/api/v1/admin/plate-change-requests/{pc2_id}/review",
            headers=self._auth_headers(admin_token),
            json={"decision": "rejected", "review_note": "Blurry photo"},
        )
        self.assertEqual(reject_resp.status_code, 200)
        self.assertEqual(reject_resp.json()["status"], "rejected")
        v2_after = self.client.get("/api/v1/vehicles/me", headers=self._auth_headers(u2_token))
        self.assertEqual(v2_after.json()["plate_number"], "51F-777.88")

    def test_06_rbac_matrix_and_admin_operator_audit(self) -> None:
        _u1_id, user_token = self._register_user("0904000001")
        _admin_id, admin_token = self._create_seeded_admin()

        # Guest (unauthenticated) -> 401
        self.assertEqual(self.client.get("/api/v1/users/me").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/vehicles/me").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/admin/users").status_code, 401)

        # User hitting Admin endpoints -> 403
        self.assertEqual(
            self.client.get("/api/v1/admin/users", headers=self._auth_headers(user_token)).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/admin/operators",
                headers=self._auth_headers(user_token),
                json={"phone": "0905000001", "password": "OpPass!123", "full_name": "Op"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get("/api/v1/admin/audit-logs", headers=self._auth_headers(user_token)).status_code,
            403,
        )

        # Admin creates Operator -> 201
        op_create = self.client.post(
            "/api/v1/admin/operators",
            headers=self._auth_headers(admin_token),
            json={"phone": "0905000001", "password": "OpPass!123", "full_name": "Gate Operator 1"},
        )
        self.assertEqual(op_create.status_code, 201, op_create.text)
        self.assertEqual(op_create.json()["role"], "operator")

        op_login = self.client.post(
            "/api/v1/auth/login",
            json={"phone": "0905000001", "password": "OpPass!123"},
        )
        self.assertEqual(op_login.status_code, 200)
        op_token = op_login.json()["access_token"]

        # Operator can view own profile, cannot hit /vehicles/me (user-only) or /admin/* (admin-only)
        self.assertEqual(
            self.client.get("/api/v1/users/me", headers=self._auth_headers(op_token)).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/vehicles",
                headers=self._auth_headers(op_token),
                json={"plate_number": "51A-111.11", "vehicle_type": "car"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get("/api/v1/admin/users", headers=self._auth_headers(op_token)).status_code,
            403,
        )

        # Admin lists users and audit logs
        users_resp = self.client.get("/api/v1/admin/users", headers=self._auth_headers(admin_token))
        self.assertEqual(users_resp.status_code, 200)
        self.assertEqual(len(users_resp.json()), 3)

        audit_resp = self.client.get("/api/v1/admin/audit-logs", headers=self._auth_headers(admin_token))
        self.assertEqual(audit_resp.status_code, 200)
        actions = {row["action"] for row in audit_resp.json()}
        self.assertIn("ADMIN_CREATED_OPERATOR", actions)
        self.assertIn("USER_REGISTERED", actions)


if __name__ == "__main__":
    unittest.main()
