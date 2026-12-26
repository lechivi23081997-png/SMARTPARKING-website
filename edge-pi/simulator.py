"""Standalone Gate, AI, Barrier, Sensor & MQTT Simulator for Smart Parking System."""

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from runtime.ai_pipeline import SimulatedAiPipeline
from runtime.hardware import SimulatedHardwareDriver
from runtime.mqtt_handler import EdgeCommandProcessor


class GateLaneSimulator:
    """Drives simulated lane flows via FastAPI REST endpoints without touching SQLite directly."""

    def __init__(
        self,
        *,
        http_client: Any,
        auth_token: str,
        device_id: int,
    ) -> None:
        self.client = http_client
        self.headers = {"Authorization": f"Bearer {auth_token}"}
        self.device_id = device_id
        self.driver = SimulatedHardwareDriver()
        self.ai = SimulatedAiPipeline()
        self.edge = EdgeCommandProcessor(device_id=device_id, driver=self.driver)

    def send_heartbeat(self, *, status: str = "online") -> dict[str, Any]:
        resp = self.client.post(
            f"/api/v1/gates/devices/{self.device_id}/heartbeat",
            headers=self.headers,
            json={"status": status, "firmware_version": self.edge.firmware_version},
        )
        resp.raise_for_status()
        return dict(resp.json())

    def command_barrier_open(
        self,
        *,
        lane_direction: str,
        plate_number: str,
        session_id: int | None = None,
        event_id: str | None = None,
    ) -> dict[str, Any]:
        resp = self.client.post(
            "/api/v1/gates/events",
            headers=self.headers,
            json={
                "device_id": self.device_id,
                "device_event_id": event_id or f"SIM-OPEN-{uuid4().hex[:8]}",
                "lane_direction": lane_direction,
                "event_type": "barrier_open_commanded",
                "sensor_confirmed": 0,
                "detected_plate": plate_number,
                "session_id": session_id,
            },
        )
        resp.raise_for_status()
        return dict(resp.json())

    def ack_backend_command(self, command_id: str) -> dict[str, Any]:
        resp = self.client.post(
            "/api/v1/gates/mqtt/ack",
            headers=self.headers,
            json={"command_id": command_id},
        )
        resp.raise_for_status()
        return dict(resp.json())

    def confirm_vehicle_passage(
        self,
        *,
        lane_direction: str,
        plate_number: str | None = None,
        slot_id: int | None = None,
        session_id: int | None = None,
        occurred_at: datetime | None = None,
    ) -> dict[str, Any]:
        passed = self.driver.simulate_vehicle_passage(lane_direction)
        if not passed:
            raise RuntimeError("Simulated loop sensor cannot confirm passage while barrier is closed.")

        ts = (occurred_at or datetime.now(timezone.utc)).isoformat()
        resp = self.client.post(
            "/api/v1/gates/events",
            headers=self.headers,
            json={
                "device_id": self.device_id,
                "device_event_id": f"SIM-PASS-{uuid4().hex[:8]}",
                "lane_direction": lane_direction,
                "event_type": "vehicle_passed_confirmed",
                "sensor_confirmed": 1,
                "detected_plate": plate_number,
                "slot_id": slot_id,
                "session_id": session_id,
                "occurred_at": ts,
            },
        )
        resp.raise_for_status()
        return dict(resp.json())
