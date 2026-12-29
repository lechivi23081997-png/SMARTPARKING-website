"""FastAPI application entry point for Smart Parking System."""

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings, validate_production_security
from app.core.database import SessionLocal, bootstrap_sqlite_wal, engine
from app.core.exceptions import DomainError
from app.core.mqtt import publish_mqtt_message
from app.services.staff_seed import ensure_fixed_staff_accounts
from app.workers.booking_expiry_worker import BookingExpiryWorker
from app.workers.file_deletion_worker import FileDeletionWorker
from app.workers.mqtt_outbox_worker import MqttOutboxWorker

logger = logging.getLogger(__name__)
settings = get_settings()


async def _run_periodic_worker(
    name: str,
    interval_seconds: float,
    work_fn: Callable[[], object],
) -> None:
    """Execute a synchronous worker safely in a background thread without blocking the event loop."""
    safe_interval = max(0.5, float(interval_seconds))
    while True:
        try:
            await asyncio.sleep(safe_interval)
            if get_settings().sqlite_db_file.exists():
                await asyncio.to_thread(work_fn)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            logger.exception("Background worker %s encountered an error; continuing loop.", name)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Bootstrap SQLite WAL once on startup and manage background workers cleanly."""
    runtime_settings = get_settings()
    validate_production_security(runtime_settings)
    if runtime_settings.sqlite_db_file.exists():
        try:
            bootstrap_sqlite_wal(engine)
        except SQLAlchemyError:
            logger.exception("Failed to bootstrap SQLite WAL mode on startup.")
        if runtime_settings.AUTO_SEED_FIXED_ACCOUNTS:
            try:
                ensure_fixed_staff_accounts(SessionLocal)
            except SQLAlchemyError:
                logger.exception("Failed to auto-seed fixed Admin/Operator accounts on startup.")

    worker_tasks: list[asyncio.Task[None]] = []
    if runtime_settings.ENABLE_BACKGROUND_WORKERS:
        booking_worker = BookingExpiryWorker()
        outbox_worker = MqttOutboxWorker()
        deletion_worker = FileDeletionWorker()

        worker_tasks = [
            asyncio.create_task(
                _run_periodic_worker(
                    "booking_expiry_worker",
                    runtime_settings.BOOKING_EXPIRY_INTERVAL_SECONDS,
                    lambda: booking_worker.run_once(SessionLocal),
                ),
                name="booking_expiry_worker",
            ),
            asyncio.create_task(
                _run_periodic_worker(
                    "mqtt_outbox_worker",
                    runtime_settings.MQTT_OUTBOX_INTERVAL_SECONDS,
                    lambda: outbox_worker.dispatch_pending(SessionLocal, publish_mqtt_message),
                ),
                name="mqtt_outbox_worker",
            ),
            asyncio.create_task(
                _run_periodic_worker(
                    "file_deletion_worker",
                    runtime_settings.FILE_DELETION_INTERVAL_SECONDS,
                    lambda: deletion_worker.run_once(SessionLocal),
                ),
                name="file_deletion_worker",
            ),
        ]

    try:
        yield
    finally:
        for task in worker_tasks:
            task.cancel()
        if worker_tasks:
            await asyncio.gather(*worker_tasks, return_exceptions=True)


def create_app(runtime_settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    cfg = runtime_settings or get_settings()
    validate_production_security(cfg)
    is_production = cfg.ENVIRONMENT.strip().lower() == "production"

    application = FastAPI(
        title=cfg.APP_NAME,
        version=cfg.APP_VERSION,
        docs_url=None if is_production else "/docs",
        redoc_url=None if is_production else "/redoc",
        openapi_url=None if is_production else "/openapi.json",
        lifespan=lifespan,
    )

    @application.exception_handler(DomainError)
    def domain_error_handler(_request: Request, exc: DomainError) -> JSONResponse:
        """Return structured JSON for domain errors."""
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "code": exc.code},
        )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(api_v1_router, prefix=cfg.API_V1_PREFIX)

    @application.get("/", tags=["Root"], summary="Root metadata")
    def read_root() -> dict[str, str]:
        """Basic root endpoint pointing callers to health check (and API docs outside production)."""
        payload = {
            "service": cfg.APP_NAME,
            "version": cfg.APP_VERSION,
            "health_url": f"{cfg.API_V1_PREFIX}/health",
        }
        if not is_production:
            payload["docs_url"] = "/docs"
        return payload

    return application


app = create_app(settings)
