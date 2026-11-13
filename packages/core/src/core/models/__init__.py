# core/src/core/models/__init__.py

from core.models.domain import DomainEvent
from core.models.events import AppCommand, CommandResult, MonitoringEvent
from core.models.manifest import AppCoreConfig, AppManifest, AppReportConfig, AppSubscription
from core.models.measurement import MeasurementEvent, Sample

# Concrete PV DomainEvents (DeviceStatusChanged, FaultDetected) live in
# ``core.models.pv_events`` and depend on ``core.signals.enums``. They are
# intentionally NOT re-exported here to keep ``core.models.__init__`` free of
# the import edge that would otherwise feed back through
# ``core.signals.__init__`` → ``core.events.edm_event`` and reintroduce the
# F3 circular-import issue. Consumers import them directly:
#   from core.models.pv_events import DeviceStatusChanged, FaultDetected

__all__ = [
    "AppCommand",
    "AppCoreConfig",
    "AppManifest",
    "AppReportConfig",
    "AppSubscription",
    "CommandResult",
    "DomainEvent",
    "MeasurementEvent",
    "MonitoringEvent",
    "Sample",
]
