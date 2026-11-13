# adapter/behavior/event_builder.py

"""EventBuilder — `MeasurementEvent` aus `SignalRegistry` + `MappingEntry`.

Spec reference: EE-07-F7-US2.

- `received_at` wird aus `SignalValue.received_at` der SignalRegistry gehoben
  (kein `datetime.now()` im Builder).
- Bei `atomic_snapshot` teilen alle Samples einer Source-Nachricht denselben
  `received_at` — wir nehmen den `received_at` des ersten gefundenen Samples
  als Event-`received_at`.
- `phase` wird aus `MappingSample.static_fields` gehoben; Rest (minus `phase`)
  landet in `Sample.extras`.
- `direction` u.ä. liegen auf Event-Ebene (`MappingEntry.static_fields`) und
  landen in `MeasurementEvent.static_fields`.
"""

from __future__ import annotations

from core.models import MeasurementEvent, Sample

from adapter.config import MappingEntry, SignalEntry
from adapter.normalize.signal_registry import SignalRegistry

_RESERVED_SAMPLE_KEYS = frozenset({"phase"})


class EventBuilder:
    def __init__(self, adapter_id: str, signals: list[SignalEntry]) -> None:
        self._adapter_id = adapter_id
        # signal_id → unit lookup
        self._units: dict[str, str] = {s.id: s.unit for s in signals if s.id is not None}

    def build(
        self, mapping_entry: MappingEntry, registry: SignalRegistry
    ) -> MeasurementEvent | None:
        samples: list[Sample] = []
        for spec in mapping_entry.samples:
            sv = registry.get(spec.signal_id)
            if sv is None:
                return None  # missing signal — defer publish
            static_fields = dict(spec.static_fields)
            phase = static_fields.pop("phase", None)
            extras = {k: str(v) for k, v in static_fields.items() if k not in _RESERVED_SAMPLE_KEYS}
            samples.append(
                Sample(
                    value=sv.value,
                    unit=self._units.get(spec.signal_id),
                    phase=str(phase) if phase is not None else None,
                    timestamp=sv.received_at,
                    extras=extras,
                )
            )

        first_received_at = registry.get(mapping_entry.samples[0].signal_id)
        assert first_received_at is not None  # guarded by None-return above

        return MeasurementEvent(
            event_name=mapping_entry.edm_event,
            samples=samples,
            received_at=first_received_at.received_at,
            source_adapter_id=self._adapter_id,
            static_fields={k: str(v) for k, v in mapping_entry.static_fields.items()},
        )
