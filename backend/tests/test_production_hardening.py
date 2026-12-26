"""Unit tests for production deploy hardening (Swagger disable, login rate-limiting, Nginx config)."""

import os
from pathlib import Path
import tempfile
import unittest

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.api.v1.auth import reset_login_rate_limiter
from app.core.config import BACKEND_ROOT, Settings, get_settings
from app.core.database import bootstrap_sqlite_wal, create_sqlite_engine, get_db
from app.main import app, create_app

REPO_ROOT = BACKEND_ROOT.parent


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
    def tearDown(self) -> None:
        reset_login_rate_limiter()
        app.dependency_overrides.clear()

    def test_swagger_and_openapi_disabled_in_production_and_enabled_in_development(self) -> None:
        prod_app = create_app(Settings(ENVIRONMENT="production", ENABLE_BACKGROUND_WORKERS=False))
        prod_client = TestClient(prod_app)
        self.assertEqual(prod_client.get("/docs").status_code, 404)
        self.assertEqual(prod_client.get("/redoc").status_code, 404)
        self.assertEqual(prod_client.get("/openapi.json").status_code, 404)
        root_prod = prod_client.get("/")
        self.assertEqual(root_prod.status_code, 200)
        self.assertNotIn("docs_url", root_prod.json())

        dev_app = create_app(Settings(ENVIRONMENT="development", ENABLE_BACKGROUND_WORKERS=False))
        dev_client = TestClient(dev_app)
        self.assertEqual(dev_client.get("/docs").status_code, 200)
        self.assertEqual(dev_client.get("/openapi.json").status_code, 200)
        root_dev = dev_client.get("/")
        self.assertEqual(root_dev.status_code, 200)
        self.assertEqual(root_dev.json().get("docs_url"), "/docs")

    def test_login_rate_limiter_blocks_after_ten_failed_attempts(self) -> None:
        reset_login_rate_limiter()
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
                headers = {"X-Forwarded-For": "203.0.113.42"}
                for idx in range(10):
                    resp = client.post(
                        "/api/v1/auth/login",
                        json={"phone": "0988776655", "password": "WrongPassword!"},
                        headers=headers,
                    )
                    self.assertEqual(
                        resp.status_code,
                        401,
                        f"Attempt {idx + 1} should return 401 before rate limit triggers",
                    )

                blocked = client.post(
                    "/api/v1/auth/login",
                    json={"phone": "0988776655", "password": "WrongPassword!"},
                    headers=headers,
                )
                self.assertEqual(blocked.status_code, 429)
                self.assertIn("Retry-After", blocked.headers)

                # Different phone from the same IP is also blocked by IP bucket
                blocked_same_ip = client.post(
                    "/api/v1/auth/login",
                    json={"phone": "0911223344", "password": "WrongPassword!"},
                    headers=headers,
                )
                self.assertEqual(blocked_same_ip.status_code, 429)

                # Different IP + different phone is not blocked
                other_client = client.post(
                    "/api/v1/auth/login",
                    json={"phone": "0911223344", "password": "WrongPassword!"},
                    headers={"X-Forwarded-For": "198.51.100.99"},
                )
                self.assertEqual(other_client.status_code, 401)
            finally:
                app.dependency_overrides.clear()
                eng.dispose()
                reset_login_rate_limiter()

    def test_nginx_production_config_contains_gzip_cache_security_and_timeouts(self) -> None:
        nginx_conf = (REPO_ROOT / "infra" / "nginx" / "smart-parking.conf").read_text(encoding="utf-8")
        required_directives = [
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
