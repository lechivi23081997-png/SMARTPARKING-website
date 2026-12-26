"""Health check endpoints for verifying backend and infrastructure readiness."""

from fastapi import APIRouter

from app.core.config import get_settings
from app.core.database import check_sqlite_status
from app.core.mqtt import check_mqtt_status

router = APIRouter(tags=["Health"])


@router.get("/health", summary="Check backend and infrastructure status")
def get_health() -> dict[str, object]:
    """Return service health plus non-blocking SQLite and MQTT status."""
    settings = get_settings()
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment": settings.ENVIRONMENT,
        "dependencies": {
            "sqlite": check_sqlite_status(),
            "mqtt": check_mqtt_status(),
        },
    }
