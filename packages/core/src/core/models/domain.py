# core/src/core/models/domain.py

"""DomainEvent base class (EE-10-F3-US1).

Architektur: 3D-1 (Pydantic-Klassen), 3A §10 (DomainEvent-Trigger).

`DomainEvent` ist die zweite EDMEvent-Variante neben `MeasurementEvent`. Diese
Datei hält bewusst nur die Basis-Klasse — konkrete PV-Events leben in
``core.models.pv_events``, damit ``core.events.edm_event`` ``DomainEvent``
ohne Enum-Abhängigkeit (und damit ohne Zirkel-Import via
``core.signals.__init__``) referenzieren kann.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DomainEvent(BaseModel):
    """Base class for all DomainEvents on the EventBus.

    Mirrors ``MeasurementEvent``'s minimum surface: ``event_name`` (used by the
    EventBus to match subscribers) and ``received_at`` (used by report
    pipelines to order events).
    """

    model_config = ConfigDict(frozen=True)

    event_name: str
    received_at: datetime
