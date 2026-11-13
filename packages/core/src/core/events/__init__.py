# core/src/core/events/__init__.py

"""EDM Event Layer — types for EventBus dispatch.

Referenz: K3 3D-1 (EDMEvent/EDMCommand), EE-07-F2 (Naming-Kaskade).
"""

from core.events.edm_event import EDMCommand, EDMEvent
from core.events.protocol import MiniApp
from core.events.subscription import EventSubscription
from core.models.domain import DomainEvent

# Concrete PV DomainEvents (DeviceStatusChanged, FaultDetected) live in
# ``core.models.pv_events`` and depend on ``core.signals.enums``. They are not
# re-exported here to avoid re-introducing the circular import via
# ``core.signals.__init__`` → ``core.events.__init__``.

__all__ = [
    "DomainEvent",
    "EDMCommand",
    "EDMEvent",
    "EventSubscription",
    "MiniApp",
]
