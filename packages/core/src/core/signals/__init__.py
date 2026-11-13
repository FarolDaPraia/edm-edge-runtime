# core/signals/__init__.py

"""Pre-Event Signal Layer — `SignalRegistry` + `EDMSignal` Type Alias.

Referenz: EE-07-F2 Naming-Kaskade.

`SignalRegistry` (in `adapter.normalize.signal_registry`) bleibt als Pre-Event-
Schicht erhalten — semantisch korrekt unterhalb der Event-Erzeugung.

`EDMSignal` ist seit dem K3-v2-Patch ein Type-Alias auf `EDMEvent | EDMCommand`,
nicht mehr ein eigenständiges Pydantic-Modell.
"""

from core.events.edm_event import EDMCommand, EDMEvent

EDMSignal = EDMEvent | EDMCommand

__all__ = ["EDMSignal"]
