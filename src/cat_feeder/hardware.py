from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


class MotorJamError(RuntimeError):
    """Raised when feed movement is commanded but material does not move."""


class DeviceController(Protocol):
    def dispense(self, grams: float) -> float:
        ...

    def retract(self, grams_or_timeout: float) -> float:
        ...

    def stop_all(self) -> None:
        ...

    def get_state(self) -> dict[str, Any]:
        ...


class PresenceSensor(Protocol):
    def cat_present(self) -> bool:
        ...


class Camera(Protocol):
    def capture_frame(self) -> bytes:
        ...


@dataclass
class SimulatedFeederDevice:
    bowl_weight_g: float = 0.0
    jam_on_dispense: bool = False
    jam_on_retract: bool = False
    stopped: bool = False

    def dispense(self, grams: float) -> float:
        if self.stopped:
            return 0.0
        if self.jam_on_dispense:
            raise MotorJamError("Dispense motor jammed")
        moved = max(0.0, grams)
        self.bowl_weight_g += moved
        return moved

    def retract(self, grams_or_timeout: float) -> float:
        if self.stopped:
            return 0.0
        if self.jam_on_retract:
            raise MotorJamError("Retract motor jammed")
        expected = max(0.0, grams_or_timeout)
        moved = min(expected, self.bowl_weight_g)
        self.bowl_weight_g -= moved
        return moved

    def stop_all(self) -> None:
        self.stopped = True

    def clear_stop(self) -> None:
        self.stopped = False

    def consume_external(self, grams: float) -> float:
        """Simulate a cat eating food from the bowl."""
        consumed = min(max(grams, 0.0), self.bowl_weight_g)
        self.bowl_weight_g -= consumed
        return consumed

    def get_state(self) -> dict[str, Any]:
        return {
            "bowl_weight_g": self.bowl_weight_g,
            "stopped": self.stopped,
            "jam_on_dispense": self.jam_on_dispense,
            "jam_on_retract": self.jam_on_retract,
        }


@dataclass
class SequencePresenceSensor:
    sequence: list[bool]
    default: bool = False
    index: int = 0

    def cat_present(self) -> bool:
        if self.index < len(self.sequence):
            value = self.sequence[self.index]
        else:
            value = self.default
        self.index += 1
        return value


@dataclass
class DummyCamera:
    payload: bytes = b"frame"

    def capture_frame(self) -> bytes:
        return self.payload
