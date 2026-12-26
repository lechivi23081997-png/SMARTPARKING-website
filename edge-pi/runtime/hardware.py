"""Hardware barrier & loop sensor abstractions (Simulated vs safe-guarded Raspberry Pi 5 GPIO)."""

from typing import Protocol


class BarrierDriver(Protocol):
    """Hardware interface for gate barrier and loop-sensor confirmation."""

    is_simulated: bool

    def open_barrier(self, lane_direction: str, command_id: str) -> None: ...

    def close_barrier(self, lane_direction: str) -> None: ...

    @property
    def is_open(self) -> bool: ...


class SimulatedHardwareDriver:
    """In-memory deterministic simulator separating command actuation from physical sensor passage."""

    is_simulated: bool = True

    def __init__(self) -> None:
        self._is_open = False
        self.open_history: list[tuple[str, str]] = []
        self.passage_history: list[str] = []

    @property
    def is_open(self) -> bool:
        return self._is_open

    def open_barrier(self, lane_direction: str, command_id: str) -> None:
        self._is_open = True
        self.open_history.append((lane_direction, command_id))

    def close_barrier(self, lane_direction: str) -> None:
        self._is_open = False

    def simulate_vehicle_passage(self, lane_direction: str) -> bool:
        """Simulate physical loop/IR sensor trigger only if barrier is currently open."""
        if not self._is_open:
            return False
        self.passage_history.append(lane_direction)
        self._is_open = False
        return True


class RaspberryPiGpioDriver:
    """Raspberry Pi 5 GPIO driver guarded against unsafe or unconfirmed hardware actuation."""

    is_simulated: bool = False

    def __init__(
        self,
        *,
        gpio_enabled: bool = False,
        entry_pin: int = 17,
        exit_pin: int = 27,
    ) -> None:
        self.gpio_enabled = gpio_enabled
        self.entry_pin = entry_pin
        self.exit_pin = exit_pin
        self._is_open = False

    @property
    def is_open(self) -> bool:
        return self._is_open

    def _require_safe_hardware(self) -> None:
        if not self.gpio_enabled:
            raise RuntimeError(
                "RaspberryPiGpioDriver refused physical GPIO actuation: gpio_enabled=False safety lock active."
            )

    def open_barrier(self, lane_direction: str, command_id: str) -> None:
        self._require_safe_hardware()
        raise RuntimeError(
            f"Physical GPIO actuation for lane={lane_direction!r}, cmd={command_id!r} requires gpiozero on Raspberry Pi OS."
        )

    def close_barrier(self, lane_direction: str) -> None:
        self._require_safe_hardware()
        self._is_open = False
