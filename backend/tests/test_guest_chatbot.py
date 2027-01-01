"""Tests for Hybrid Guest Chatbot (Groq/Gemini API + live DB snapshot + smart offline fallback + rate limit)."""

from collections.abc import Generator
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import httpx
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.public import reset_chat_rate_limiter
from app.core.config import BACKEND_ROOT, get_settings
from app.core.database import bootstrap_sqlite_wal, create_sqlite_engine, get_db
from app.main import app

SCRIPTS_DIR = BACKEND_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from seed_demo import seed_demo_data  # noqa: E402


class GuestChatbotTestCase(unittest.TestCase):
    """Verify offline mode, mocked Gemini success, timeout/error fallback, and IP rate limiting."""

    def setUp(self) -> None:
        reset_chat_rate_limiter()
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_chatbot.db"
        self._saved_env = {
            key: os.environ.get(key)
            for key in (
                "SQLITE_DB_PATH",
                "JWT_SECRET_KEY",
                "ENVIRONMENT",
                "GROQ_API_KEY",
                "GROQ_MODEL",
                "GEMINI_API_KEY",
                "GEMINI_MODEL",
            )
        }
        os.environ["SQLITE_DB_PATH"] = str(self.db_path)
        os.environ["JWT_SECRET_KEY"] = "test-chatbot-ephemeral-signing-key-32bytes!"
        os.environ["ENVIRONMENT"] = "development"
        # Keep both external providers disabled unless a specific test enables one with a mocked HTTP layer.
        os.environ["GROQ_API_KEY"] = ""
        os.environ["GROQ_MODEL"] = "openai/gpt-oss-20b"
        os.environ["GEMINI_API_KEY"] = ""
        os.environ["GEMINI_MODEL"] = "gemini-2.5-flash"
        get_settings.cache_clear()

        alembic_cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
        alembic_cfg.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{self.db_path.as_posix()}")
        command.upgrade(alembic_cfg, "head")

        self.engine = create_sqlite_engine(f"sqlite+pysqlite:///{self.db_path.as_posix()}")
        self.addCleanup(self.tmpdir.cleanup)
        self.addCleanup(self.engine.dispose)
        bootstrap_sqlite_wal(self.engine)
        self.TestSessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        seed_demo_data(session_factory=self.TestSessionLocal, demo_password="DemoPass@123")

        def override_get_db() -> Generator[Session, None, None]:
            db = self.TestSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        for key, val in self._saved_env.items():
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val
        get_settings.cache_clear()
        reset_chat_rate_limiter()

    def test_01_offline_mode_returns_live_availability_pricing_and_fee_estimate(self) -> None:
        # Availability
        r_avail = self.client.post("/api/v1/public/chat", json={"message": "Còn bao nhiêu chỗ trống?"})
        self.assertEqual(r_avail.status_code, 200)
        body_avail = r_avail.json()
        self.assertEqual(body_avail["mode"], "offline")
        self.assertIn("16/16", body_avail["reply"])
        self.assertIn("8/8", body_avail["reply"])
        self.assertIn("A01", body_avail["reply"])
        self.assertTrue(len(body_avail["actions"]) >= 1)
        self.assertTrue(len(body_avail["suggestions"]) >= 1)

        # Fee estimate: car 3 hours = 180 min -> 20,000 (first 60m) + 4 * 10,000 (extra 120m / 30m) = 60,000 đ
        r_fee = self.client.post(
            "/api/v1/public/chat",
            json={"message": "Gửi ô tô 3 tiếng hết bao nhiêu?"},
        )
        self.assertEqual(r_fee.status_code, 200)
        body_fee = r_fee.json()
        self.assertEqual(body_fee["mode"], "offline")
        self.assertIn("60.000", body_fee["reply"])

        # Pricing table
        r_price = self.client.post("/api/v1/public/chat", json={"message": "Bảng giá gửi xe?"})
        self.assertEqual(r_price.status_code, 200)
        body_price = r_price.json()
        self.assertEqual(body_price["mode"], "offline")
        self.assertIn("20.000", body_price["reply"])
        self.assertIn("5.000", body_price["reply"])

    def test_02_gemini_mode_returns_ai_reply_when_key_configured(self) -> None:
        os.environ["GEMINI_API_KEY"] = "fake-gemini-key-for-mock-test"
        get_settings.cache_clear()

        mock_response = httpx.Response(
            status_code=200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "Bãi xe hiện còn 16/16 chỗ trống, bạn có thể đặt ô A01 ngay nhé!"}
                            ]
                        }
                    }
                ]
            },
        )
        with patch("app.services.chatbot_service.httpx.AsyncClient.post", new=AsyncMock(return_value=mock_response)) as mock_post:
            resp = self.client.post(
                "/api/v1/public/chat",
                json={
                    "message": "Tôi muốn tìm chỗ đỗ ô tô ngay",
                    "history": [{"role": "user", "content": "Xin chào"}],
                },
            )
        mock_post.assert_awaited_once()
        self.assertEqual(
            mock_post.await_args.kwargs.get("headers"),
            {"x-goog-api-key": "fake-gemini-key-for-mock-test"},
        )
        self.assertNotIn("params", mock_post.await_args.kwargs)
        self.assertNotIn("key=", str(mock_post.await_args.args[0]))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["mode"], "gemini")
        self.assertIn("16/16", data["reply"])
        self.assertTrue(len(data["actions"]) >= 1)

    def test_03_gemini_timeout_falls_back_gracefully_to_offline(self) -> None:
        os.environ["GEMINI_API_KEY"] = "fake-gemini-key-for-timeout-test"
        get_settings.cache_clear()

        with patch(
            "app.services.chatbot_service.httpx.AsyncClient.post",
            new=AsyncMock(side_effect=httpx.ReadTimeout("Simulated timeout")),
        ):
            resp = self.client.post(
                "/api/v1/public/chat",
                json={"message": "Còn chỗ trống không?"},
            )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["mode"], "offline")
        self.assertIn("16/16", data["reply"])

    def test_04_rate_limit_blocks_over_20_requests_per_minute(self) -> None:
        for _ in range(20):
            res = self.client.post("/api/v1/public/chat", json={"message": "Chào"})
            self.assertEqual(res.status_code, 200)
        blocked = self.client.post("/api/v1/public/chat", json={"message": "Chào"})
        self.assertEqual(blocked.status_code, 429)

    def test_05_groq_mode_returns_ai_reply_when_key_configured(self) -> None:
        os.environ["GROQ_API_KEY"] = "fake-groq-key-for-mock-test"
        get_settings.cache_clear()

        groq_response = httpx.Response(
            status_code=200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Khu Ô tô đang còn 8/8 chỗ trống, bạn có thể đặt ô A01 ngay nhé!",
                        }
                    }
                ]
            },
        )
        with patch(
            "app.services.chatbot_service.httpx.AsyncClient.post",
            new=AsyncMock(return_value=groq_response),
        ) as mock_post:
            resp = self.client.post(
                "/api/v1/public/chat",
                json={
                    "message": "Tôi muốn tìm chỗ đỗ ô tô ngay",
                    "history": [
                        {"role": "user", "content": "Xin chào"},
                        {"role": "assistant", "content": "Chào bạn!"},
                    ],
                },
            )

        self.assertEqual(resp.status_code, 200, resp.text)
        data = resp.json()
        self.assertEqual(data["mode"], "groq")
        self.assertIn("8/8", data["reply"])
        self.assertTrue(len(data["actions"]) >= 1)

        mock_post.assert_awaited_once()
        call = mock_post.await_args
        self.assertEqual(call.args[0], "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(call.kwargs["headers"], {"Authorization": "Bearer fake-groq-key-for-mock-test"})
        body = call.kwargs["json"]
        self.assertEqual(body["model"], "openai/gpt-oss-20b")
        self.assertEqual(body["temperature"], 0.4)
        self.assertEqual(body["max_tokens"], 320)
        messages = body["messages"]
        self.assertEqual(messages[0]["role"], "system")
        # The shared system prompt must embed the live SQLite parking snapshot.
        self.assertIn("16/16", messages[0]["content"])
        # system + the two supplied history turns + the current user message.
        self.assertEqual([m["role"] for m in messages], ["system", "user", "assistant", "user"])
        self.assertEqual(messages[-1]["content"], "Tôi muốn tìm chỗ đỗ ô tô ngay")

    def test_06_groq_http_401_falls_back_to_offline(self) -> None:
        os.environ["GROQ_API_KEY"] = "fake-groq-key-invalid"
        get_settings.cache_clear()

        unauthorized = httpx.Response(status_code=401, json={"error": {"message": "Invalid API Key"}})
        with patch(
            "app.services.chatbot_service.httpx.AsyncClient.post",
            new=AsyncMock(return_value=unauthorized),
        ) as mock_post:
            resp = self.client.post(
                "/api/v1/public/chat",
                json={"message": "Còn chỗ trống không?"},
            )

        self.assertEqual(resp.status_code, 200, resp.text)
        data = resp.json()
        # Gemini key stays empty in setUp, so a Groq auth failure must land on the offline rules.
        self.assertEqual(data["mode"], "offline")
        self.assertIn("16/16", data["reply"])
        mock_post.assert_awaited_once()

    def test_07_groq_rate_limited_then_gemini_succeeds(self) -> None:
        os.environ["GROQ_API_KEY"] = "fake-groq-key"
        os.environ["GEMINI_API_KEY"] = "fake-gemini-key"
        get_settings.cache_clear()

        def _route_post(*args: object, **_kwargs: object) -> httpx.Response:
            url = str(args[0]) if args else ""
            if "groq.com" in url:
                return httpx.Response(status_code=429, json={"error": {"message": "Rate limited"}})
            return httpx.Response(
                status_code=200,
                json={
                    "candidates": [
                        {"content": {"parts": [{"text": "Gemini fallback reply."}]}}
                    ]
                },
            )

        with patch(
            "app.services.chatbot_service.httpx.AsyncClient.post",
            new=AsyncMock(side_effect=_route_post),
        ) as mock_post:
            resp = self.client.post(
                "/api/v1/public/chat",
                json={"message": "Hỏi chung chung một chút"},
            )

        self.assertEqual(resp.status_code, 200, resp.text)
        data = resp.json()
        self.assertEqual(data["mode"], "gemini")
        self.assertIn("Gemini fallback", data["reply"])
        # Groq is attempted first; after its 429 the chain continues to Gemini.
        self.assertEqual(mock_post.await_count, 2)
        called_urls = [str(call.args[0]) for call in mock_post.await_args_list]
        self.assertIn("https://api.groq.com/openai/v1/chat/completions", called_urls[0])
        self.assertIn("generativelanguage.googleapis.com", called_urls[1])

    def test_08_groq_timeout_falls_back_to_offline(self) -> None:
        os.environ["GROQ_API_KEY"] = "fake-groq-key-timeout"
        get_settings.cache_clear()

        with patch(
            "app.services.chatbot_service.httpx.AsyncClient.post",
            new=AsyncMock(side_effect=httpx.ReadTimeout("Groq simulated timeout")),
        ):
            resp = self.client.post(
                "/api/v1/public/chat",
                json={"message": "Giá gửi xe máy?"},
            )

        self.assertEqual(resp.status_code, 200, resp.text)
        data = resp.json()
        # No Gemini key in this test, so a Groq timeout must degrade all the way to the offline pricing reply.
        self.assertEqual(data["mode"], "offline")
        self.assertIn("5.000", data["reply"])
