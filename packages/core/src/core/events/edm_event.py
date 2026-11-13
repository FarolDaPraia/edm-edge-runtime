# core/src/core/events/edm_event.py

"""`EDMEvent` / `EDMCommand` Type Aliases.

K3 3D-1: ``EDMEvent = MeasurementEvent | DomainEvent``. EE-10-F3 introduces
the `DomainEvent` arm of the union (PV `DeviceStatusChanged` + `FaultDetected`).

`EDMCommand` ist im EE-07 Walking Skeleton nicht aktiv (Connector Client liefert
INBOUND Commands erst Post-F4); wir behalten den Alias als Forward-Decl für die
Bus-Signatur.
"""

from __future__ import annotations

from core.models.domain import DomainEvent
from core.models.events import AppCommand
from core.models.measurement import MeasurementEvent

EDMEvent = MeasurementEvent | DomainEvent
EDMCommand = AppCommand
