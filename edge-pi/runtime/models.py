"""Dataclasses for Edge Pi commands, ACKs, simulated AI outputs, and health state."""

from dataclasses import dataclass


@dataclass(frozen=True)
class BarrierCommand:
    command_id: str
    action: str
    lane_direction: str
    device_id: int
    gate_event_id: int | None = None
    session_id: int | None = None
    reason: str | None = None


@dataclass(frozen=True)
class CommandAck:
    command_id: str
    received: bool
    duplicate: bool
    barrier_opened: bool
    safe_mode_blocked: bool
    note: str


@dataclass(frozen=True)
class PlateDetectionResult:
    plate_number: str
    confidence: float
    snapshot_image_path: str
    simulated: bool = True


@dataclass(frozen=True)
class FaceDetectionResult:
    detected: bool
    confidence: float
    account_hint_id: int | None = None
    simulated: bool = True


@dataclass(frozen=True)
class EdgeHealthStatus:
    device_id: int
    connected: bool
    safe_mode: bool
    barrier_is_open: bool
    firmware_version: str
