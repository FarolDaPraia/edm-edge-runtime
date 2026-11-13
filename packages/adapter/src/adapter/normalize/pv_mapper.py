# adapter/normalize/pv_mapper.py

"""PvDomainEventMapper — FLANK signal change → typed PV DomainEvent.

EE-10-F3-US2.

Architektur (3A §10): die BehaviorEngine erkennt FLANK-Trigger generisch
(EE-10-F2-US4); dieser Mapper übersetzt rohe Registerwerte in semantische
DomainEvent-Instanzen für PV-Anlagen.

Scope-Abgrenzung:
- F2-US4 = generische FLANK-Erkennung (Wertänderung → Trigger).
- F3-US2 = PV-Mapper: FLANK-Trigger auf 32000/32008 → Pydantic-Instanz.
"""

from __future__ import annotations

from datetime import UTC, datetime

from core.models.domain import DomainEvent
from core.models.pv_events import DeviceStatusChanged, FaultDetected
from core.models.pv_faults import lookup
from core.signals.enums import DeviceStatus

# Signal IDs from sun2000.yaml — keep in sync with adapters/sun2000.yaml.
SIGNAL_DEVICE_STATUS = "device_status"
SIGNAL_FAULT_CODE = "fault_code"

# SUN2000MA Issue 08, Table 3-2 — register code → semantic state.
_STATUS_REGISTER_CODE_TO_ENUM: dict[int, DeviceStatus] = {
    0x0200: DeviceStatus.RUNNING,
    0x0808: DeviceStatus.FAULT,
    0x0002: DeviceStatus.SHUTDOWN,
    0x0004: DeviceStatus.STANDBY,
}


def _decode_device_status(raw_value: float | None) -> DeviceStatus | None:
    if raw_value is None:
        return None
    return _STATUS_REGISTER_CODE_TO_ENUM.get(int(raw_value))


class PvDomainEventMapper:
    """Stateless conversion from FLANK signal change to PV DomainEvent."""

    def handles(self, signal_id: str) -> bool:
        """Return True iff ``map()`` is authoritative for the given signal_id.

        Distinguishes "intentionally suppressed event" (e.g. ``fault_code == 0``)
        from "this mapper is unaware of the signal", so the BehaviorEngine can
        decide whether to fall back to the generic EventBuilder.
        """
        return signal_id in (SIGNAL_DEVICE_STATUS, SIGNAL_FAULT_CODE)

    def map(
        self,
        signal_id: str,
        raw_value: float,
        previous_value: float | None,
    ) -> DomainEvent | None:
        """Return a typed DomainEvent or None if no event should be emitted.

        - ``device_status`` + value change → ``DeviceStatusChanged``.
        - ``fault_code`` + non-zero current value → ``FaultDetected``.
        - ``fault_code`` + value 0 → ``None`` (clearing the fault, AC4).
        - Any other signal → ``None``.
        """
        if signal_id == SIGNAL_DEVICE_STATUS:
            current = _decode_device_status(raw_value)
            if current is None:
                return None
            previous = _decode_device_status(previous_value)
            return DeviceStatusChanged(
                status=current,
                previous_status=previous,
                received_at=datetime.now(tz=UTC),
            )
        if signal_id == SIGNAL_FAULT_CODE:
            code = int(raw_value)
            if code == 0:
                return None
            return FaultDetected(
                fault_code=code,
                fault_description=lookup(code),
                received_at=datetime.now(tz=UTC),
            )
        return None
