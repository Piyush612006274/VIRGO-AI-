"""Capability state derived from explicit provider observations, never imports."""

from dataclasses import dataclass
from enum import StrEnum
from threading import RLock


class CapabilityState(StrEnum):
    INSTALLED = "installed"
    READY = "ready"
    MISSING_MODEL = "missing_model"
    UNAVAILABLE = "unavailable"
    ERROR = "error"


@dataclass(frozen=True)
class CapabilityStatus:
    name: str
    state: CapabilityState
    detail: str


class CapabilityRegistry:
    def __init__(self) -> None:
        self._lock = RLock()
        self._entries: dict[str, CapabilityStatus] = {}

    def record(
        self, name: str, state: CapabilityState, detail: str
    ) -> CapabilityStatus:
        status = CapabilityStatus(name, CapabilityState(state), detail)
        with self._lock:
            self._entries[name] = status
        return status

    def snapshot(self) -> tuple[CapabilityStatus, ...]:
        with self._lock:
            return tuple(self._entries[key] for key in sorted(self._entries))
