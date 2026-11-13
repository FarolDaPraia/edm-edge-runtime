# core/src/core/models/pv_events.py

"""Concrete PV DomainEvents (EE-10-F3-US1).

Trennt die Pydantic-Klassen mit Enum-Abhängigkeit von der ``DomainEvent`` Basis,
um Zirkel-Imports über ``core.signals.__init__`` zu vermeiden — siehe
``core.models.domain`` Docstring.
"""

from __future__ import annotations

from core.models.domain import DomainEvent
from core.signals.enums import DeviceStatus


class DeviceStatusChanged(DomainEvent):
    """Inverter device status transitioned from ``previous_status`` to ``status``."""

    event_name: str = "DeviceStatusChanged"
    status: DeviceStatus
    previous_status: DeviceStatus | None = None


class FaultDetected(DomainEvent):
    """Inverter raised a non-zero fault code."""

    event_name: str = "FaultDetected"
    fault_code: int
    fault_description: str
