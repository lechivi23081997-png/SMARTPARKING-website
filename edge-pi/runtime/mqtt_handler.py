"""Edge MQTT command handler enforcing command_id idempotency and offline safe_mode."""

import json

from runtime.hardware import BarrierDriver
from runtime.models import BarrierCommand, CommandAck, EdgeHealthStatus


class EdgeCommandProcessor:
    """Processes backend-issued barrier commands without ever deciding entry/exit rules locally."""

    def __init__(self, *, device_id: int, driver: BarrierDriver, firmware_version: str = "1.0.0-sim") -> None:
        self.device_id = device_id
        self.driver = driver
        self.firmware_version = firmware_version
        self.connected: bool = True
        self.safe_mode: bool = False
        self.processed_command_ids: set[str] = set()

    def set_connection_state(self, *, connected: bool) -> None:
        self.connected = connected
        # Offline safe mode prevents unattended local barrier actuation.
        self.safe_mode = not connected
        if self.safe_mode and self.driver.is_open:
            self.driver.close_barrier("all")

    def parse_command(self, payload_json: str) -> BarrierCommand:
        raw = json.loads(payload_json)
        return BarrierCommand(
            command_id=str(raw["command_id"]),
            action=str(raw["action"]),
            lane_direction=str(raw["lane_direction"]),
            device_id=int(raw["device_id"]),
            gate_event_id=raw.get("gate_event_id"),
            session_id=raw.get("session_id"),
            reason=raw.get("reason"),
        )

    def handle_command(self, payload_json: str) -> CommandAck:
        cmd = self.parse_command(payload_json)
        if self.safe_mode or not self.connected:
            return CommandAck(
                command_id=cmd.command_id,
                received=False,
                duplicate=False,
                barrier_opened=False,
                safe_mode_blocked=True,
                note="Edge node in safe_mode while disconnected; actuation refused.",
            )

        if cmd.command_id in self.processed_command_ids:
            return CommandAck(
                command_id=cmd.command_id,
                received=True,
                duplicate=True,
                barrier_opened=False,
                safe_mode_blocked=False,
                note="Duplicate command_id ignored idempotently.",
            )

        if cmd.action in ("open_barrier", "manual_open_barrier"):
            self.driver.open_barrier(cmd.lane_direction, cmd.command_id)
            self.processed_command_ids.add(cmd.command_id)
            return CommandAck(
                command_id=cmd.command_id,
                received=True,
                duplicate=False,
                barrier_opened=True,
                safe_mode_blocked=False,
                note="Command ACKed and barrier actuated (not yet vehicle passage).",
            )

        self.processed_command_ids.add(cmd.command_id)
        return CommandAck(
            command_id=cmd.command_id,
            received=True,
            duplicate=False,
            barrier_opened=False,
            safe_mode_blocked=False,
            note=f"Unhandled action {cmd.action!r} acknowledged.",
        )

    def health_status(self) -> EdgeHealthStatus:
        return EdgeHealthStatus(
            device_id=self.device_id,
            connected=self.connected,
            safe_mode=self.safe_mode,
            barrier_is_open=self.driver.is_open,
            firmware_version=self.firmware_version,
        )
