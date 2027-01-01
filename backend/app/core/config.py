"""Application settings loaded from environment variables or .env."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

BACKEND_ROOT = Path(__file__).resolve().parents[2]

INSECURE_JWT_PLACEHOLDERS = ("replace_with", "changeme", "dev-secret")
INSECURE_DEFAULT_STAFF_PASSWORDS = frozenset({"Admin@123456", "Operator@123456"})


def validate_production_security(cfg: "Settings") -> None:
    """Fail-fast guard blocking weak/placeholder secrets or default staff seed passwords in production."""
    if cfg.ENVIRONMENT.strip().lower() != "production":
        return

    secret = cfg.JWT_SECRET_KEY.strip()
    secret_lower = secret.lower()
    if len(secret) < 32 or any(marker in secret_lower for marker in INSECURE_JWT_PLACEHOLDERS):
        raise RuntimeError(
            "Production startup refused: JWT_SECRET_KEY must be at least 32 characters "
            "and must not contain placeholder values (replace_with, changeme, dev-secret)."
        )

    if cfg.AUTO_SEED_FIXED_ACCOUNTS:
        if (
            cfg.DEFAULT_ADMIN_PASSWORD in INSECURE_DEFAULT_STAFF_PASSWORDS
            or cfg.DEFAULT_OPERATOR_PASSWORD in INSECURE_DEFAULT_STAFF_PASSWORDS
        ):
            raise RuntimeError(
                "Production startup refused: AUTO_SEED_FIXED_ACCOUNTS cannot run with default "
                "sample passwords (Admin@123456 / Operator@123456). Set strong passwords or disable auto-seed."
            )


class Settings(BaseSettings):
    """Centralized backend configuration."""

    APP_NAME: str = "Smart Parking API"
    APP_VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"
    API_V1_PREFIX: str = "/api/v1"

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    SQLITE_DB_PATH: str = "storage/smart_parking.db"

    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_HOURS: int = 24

    PAYMENT_WEBHOOK_SECRET: str = ""

    BANK_CODE: str = "MB"
    BANK_ACCOUNT_NUMBER: str = ""
    BANK_ACCOUNT_NAME: str = ""
    SEPAY_API_KEY: str = ""

    AUTO_SEED_FIXED_ACCOUNTS: bool = True
    DEFAULT_ADMIN_PHONE: str = "0900000001"
    DEFAULT_ADMIN_PASSWORD: str = "Admin@123456"
    DEFAULT_ADMIN_FULL_NAME: str = "Quản trị viên Hệ thống"
    DEFAULT_ADMIN_EMAIL: str = "admin@smartparking.local"

    DEFAULT_OPERATOR_PHONE: str = "0900000002"
    DEFAULT_OPERATOR_PASSWORD: str = "Operator@123456"
    DEFAULT_OPERATOR_FULL_NAME: str = "Nhân viên Trực cổng"
    DEFAULT_OPERATOR_EMAIL: str = "operator@smartparking.local"

    ENABLE_BACKGROUND_WORKERS: bool = True
    BOOKING_EXPIRY_INTERVAL_SECONDS: int = 30
    MQTT_OUTBOX_INTERVAL_SECONDS: int = 2
    FILE_DELETION_INTERVAL_SECONDS: int = 300

    MQTT_HOST: str = "127.0.0.1"
    MQTT_PORT: int = 1883

    # Optional Guest Chatbot — Groq is tried first (OpenAI-compatible free tier), then Gemini, then offline
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-20b"

    # Optional Guest Chatbot (Gemini REST API with automatic smart offline fallback)
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    CHATBOT_TIMEOUT_SECONDS: float = 8.0

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def sqlite_db_file(self) -> Path:
        """Resolve SQLite database path relative to backend root when not absolute."""
        raw_path = Path(self.SQLITE_DB_PATH)
        if raw_path.is_absolute():
            return raw_path
        return BACKEND_ROOT / raw_path

    @property
    def sqlalchemy_database_uri(self) -> str:
        """Build SQLAlchemy SQLite URI using POSIX slashes."""
        return f"sqlite+pysqlite:///{self.sqlite_db_file.as_posix()}"


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
