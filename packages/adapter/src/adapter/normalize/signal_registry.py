# adapter/normalize/signal_registry.py

"""SignalRegistry — Pre-Event-Schicht: letzter Wert + `received_at` pro Signal.

Spec reference: EE-07-F7-US2 (`SignalValue(value, received_at)`).

`received_at` wird vom Adapter-Format aus dem `IngressBuffer.get()`-Tupel
durchgereicht. Bei `atomic_snapshot` teilen alle Samples einer Source-Nachricht
denselben `received_at`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class SignalValue:
    value: float
    received_at: datetime


class SignalRegistry:
    def __init__(self) -> None:
        self._values: dict[str, SignalValue] = {}

    def update(self, signal_id: str, value: SignalValue) -> None:
        self._values[signal_id] = value

    def get(self, signal_id: str) -> SignalValue | None:
        return self._values.get(signal_id)

    def has(self, signal_id: str) -> bool:
        return signal_id in self._values
