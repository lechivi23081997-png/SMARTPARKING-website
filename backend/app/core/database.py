"""SQLAlchemy SQLite engine, PRAGMA enforcement, WAL bootstrap, and transaction helpers."""

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
import sqlite3

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def _apply_sqlite_connection_pragmas(dbapi_connection: sqlite3.Connection, _record: object) -> None:
    """Apply mandatory per-connection SQLite PRAGMAs (excluding one-time WAL mode)."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys = ON;")
        cursor.execute("PRAGMA busy_timeout = 5000;")
        cursor.execute("PRAGMA synchronous = NORMAL;")
        cursor.execute("PRAGMA temp_store = MEMORY;")
        cursor.execute("PRAGMA cache_size = -16000;")
    finally:
        cursor.close()


def create_sqlite_engine(database_url: str | URL) -> Engine:
    """Create a SQLite SQLAlchemy engine with per-connection PRAGMA listener."""
    sqlite_engine = create_engine(
        database_url,
        connect_args={"check_same_thread": False},
        future=True,
    )
    event.listen(sqlite_engine, "connect", _apply_sqlite_connection_pragmas)
    return sqlite_engine


def bootstrap_sqlite_wal(target_engine: Engine) -> str:
    """Enable WAL mode once during database initialization."""
    with target_engine.connect() as conn:
        mode = conn.execute(text("PRAGMA journal_mode = WAL;")).scalar_one()
        conn.commit()
    return str(mode).lower()


settings = get_settings()
engine = create_sqlite_engine(settings.sqlalchemy_database_uri)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


def get_db() -> Generator[Session, None, None]:
    """Yield a scoped SQLAlchemy session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def begin_immediate(session: Session) -> Generator[Session, None, None]:
    """Execute a write transaction acquiring a SQLite RESERVED lock immediately."""
    if session.in_transaction():
        raise RuntimeError("begin_immediate() cannot be called inside an existing transaction.")
    conn = session.connection()
    conn.exec_driver_sql("BEGIN IMMEDIATE")
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise


def check_sqlite_status() -> dict[str, str | int]:
    """Check SQLite database file readiness without creating a new file implicitly."""
    db_file: Path = settings.sqlite_db_file
    result: dict[str, str | int] = {"path": str(db_file)}

    if not db_file.exists():
        result["status"] = "not_initialized"
        result["detail"] = "SQLite database file does not exist yet (run alembic upgrade head)."
        return result

    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            journal_mode = conn.execute(text("PRAGMA journal_mode;")).scalar_one()
            foreign_keys = conn.execute(text("PRAGMA foreign_keys;")).scalar_one()
        result["status"] = "connected"
        result["journal_mode"] = str(journal_mode)
        result["foreign_keys"] = int(foreign_keys)
        result["detail"] = "SQLite connection succeeded."
    except SQLAlchemyError as exc:
        result["status"] = "error"
        result["detail"] = str(exc.__class__.__name__)

    return result
