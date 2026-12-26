"""MQTT client helper skeleton (Paho-MQTT) for future broker integration."""

import socket

import paho.mqtt.client as mqtt
import paho.mqtt.publish as mqtt_publish

from app.core.config import get_settings


def create_mqtt_client(client_id: str = "smart-parking-backend") -> mqtt.Client:
    """Create a Paho MQTT v2 client instance without auto-connecting at import time."""
    return mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=client_id,
    )


def publish_mqtt_message(topic: str, payload: str, *, qos: int = 1) -> None:
    """Publish a single MQTT message to the configured Mosquitto broker."""
    settings = get_settings()
    mqtt_publish.single(
        topic=topic,
        payload=payload,
        qos=qos,
        hostname=settings.MQTT_HOST,
        port=settings.MQTT_PORT,
        client_id="smart-parking-outbox-worker",
        keepalive=10,
    )


def check_mqtt_status(timeout_seconds: float = 0.3) -> dict[str, str | int]:
    """Check whether the configured Eclipse Mosquitto TCP port is reachable."""
    settings = get_settings()
    result: dict[str, str | int] = {
        "host": settings.MQTT_HOST,
        "port": settings.MQTT_PORT,
    }

    try:
        with socket.create_connection((settings.MQTT_HOST, settings.MQTT_PORT), timeout=timeout_seconds):
            result["status"] = "reachable"
            result["detail"] = "MQTT broker TCP port is reachable."
    except OSError:
        result["status"] = "unreachable"
        result["detail"] = "MQTT broker port is not reachable (start Docker Compose mosquitto service)."

    return result
