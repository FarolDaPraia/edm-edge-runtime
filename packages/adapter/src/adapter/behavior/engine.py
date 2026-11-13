# adapter/behavior/engine.py

"""BehaviorEngine — Trigger-Logik pro `MappingEntry` (event-zentriert).

Spec reference: EE-07-F7-US1, EE-07-F7-US3, EE-10-F2-US4.

Behavior-Typen:
- `HIGH_FREQ_1S`: Timer-Trigger 1x/Sekunde
- `LOW_FREQ`: Wertänderung mit Delta-Schwelle (`LOW_FREQ_DELTA`)
- `ONE_CHANGE`: einmalig bei erster Wertänderung; Flag bleibt gesetzt
- `FLANK`: jede Wertänderung; Initial-State (``None → A``) feuert kein Event
  (verhindert Event-Spam beim Adapter-Start), erst ``A → B`` triggert.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable

from core.behavior import LOW_FREQ_DELTA
from core.signals.enums import BehaviorType
from event_bus import EventBus

from adapter.behavior.event_builder import EventBuilder
from adapter.config import MappingEntry
from adapter.normalize.pv_mapper import PvDomainEventMapper
from adapter.normalize.signal_registry import SignalRegistry

logger = logging.getLogger(__name__)

HIGH_FREQ_PERIOD_S = 1.0


def _entry_key(entry: MappingEntry) -> str:
    """Stable key per MappingEntry (`edm_event` + signal-id-tuple)."""
    return f"{entry.edm_event}::{','.join(s.signal_id for s in entry.samples)}"


class BehaviorEngine:
    def __init__(
        self,
        mapping: Iterable[MappingEntry],
        signal_registry: SignalRegistry,
        event_builder: EventBuilder,
        event_bus: EventBus,
        domain_event_mapper: PvDomainEventMapper | None = None,
    ) -> None:
        self._mapping: list[MappingEntry] = list(mapping)
        self._registry = signal_registry
        self._builder = event_builder
        self._bus = event_bus
        # EE-10-F3-US2: when set, FLANK transitions on PV signals are converted
        # to typed DomainEvents (DeviceStatusChanged / FaultDetected) and
        # published instead of the generic EventBuilder MeasurementEvent.
        self._domain_event_mapper = domain_event_mapper
        self._task: asyncio.Task[None] | None = None
        self._last_published_value: dict[str, float] = {}  # entry_key → last value (LOW_FREQ)
        self._one_change_fired: dict[str, bool] = {}  # entry_key → fired flag
        # FLANK state: per-entry last *seen* signal value (None until first poll).
        self._flank_last_value: dict[str, float | None] = {}

    async def start(self) -> None:
        if self._task is not None:
            raise RuntimeError("BehaviorEngine already started")
        self._task = asyncio.create_task(self._tick_loop())

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None

    async def _tick_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(HIGH_FREQ_PERIOD_S)
                self._high_freq_tick()
        except asyncio.CancelledError:
            raise

    def _high_freq_tick(self) -> None:
        for entry in self._mapping:
            if entry.behavior == BehaviorType.HIGH_FREQ_1S:
                self._publish_if_ready(entry)

    def on_signal_update(self, signal_id: str) -> None:
        """Adapter-Hook: Aufruf nach jedem `SignalRegistry.update()`.

        Triggert `LOW_FREQ` und `ONE_CHANGE` event-zentriert. `HIGH_FREQ_1S` wird
        ausschließlich vom Timer getrieben. `FLANK` raised — FLANK-Mappings dürfen
        in EE-07 nicht konfiguriert sein.
        """
        for entry in self._mapping:
            if not any(s.signal_id == signal_id for s in entry.samples):
                continue
            if entry.behavior == BehaviorType.LOW_FREQ:
                self._maybe_publish_low_freq(entry)
            elif entry.behavior == BehaviorType.ONE_CHANGE:
                self._maybe_publish_one_change(entry)
            elif entry.behavior == BehaviorType.FLANK:
                self._maybe_publish_flank(entry)
            # HIGH_FREQ_1S: ignored on signal-update — timer-driven only

    def _maybe_publish_low_freq(self, entry: MappingEntry) -> None:
        triggering = self._extract_first_value(entry)
        if triggering is None:
            return
        key = _entry_key(entry)
        last = self._last_published_value.get(key)
        if last is not None and abs(triggering - last) < LOW_FREQ_DELTA:
            return
        if self._publish_if_ready(entry):
            self._last_published_value[key] = triggering

    def _maybe_publish_flank(self, entry: MappingEntry) -> None:
        """Edge-trigger: publish only on real value change.

        State is per ``entry_key`` and isolated from other signals (no
        cross-signal bleeding). On the first observation we record the value
        and stay silent — the next non-equal observation produces the event.

        When a ``PvDomainEventMapper`` is wired in (EE-10-F3-US2/US4), we
        delegate to it to produce a typed ``DomainEvent`` (skipping the
        generic ``EventBuilder``). Falling back to the EventBuilder keeps
        legacy / non-PV FLANK mappings working.
        """
        triggering = self._extract_first_value(entry)
        if triggering is None:
            return
        key = _entry_key(entry)
        previous = self._flank_last_value.get(key)
        if previous is None:
            self._flank_last_value[key] = triggering
            return
        if triggering == previous:
            return

        signal_id = entry.samples[0].signal_id
        mapper = self._domain_event_mapper
        if mapper is not None and mapper.handles(signal_id):
            domain_event = mapper.map(signal_id, triggering, previous)
            if domain_event is not None:
                self._bus.publish(domain_event)
            # Authoritative for PV signals: even when the mapper suppresses
            # the event (e.g. fault_code → 0), advance flank state and don't
            # fall back to the MeasurementEvent path.
            self._flank_last_value[key] = triggering
            return

        if self._publish_if_ready(entry):
            self._flank_last_value[key] = triggering

    def _maybe_publish_one_change(self, entry: MappingEntry) -> None:
        key = _entry_key(entry)
        if self._one_change_fired.get(key):
            return
        triggering = self._extract_first_value(entry)
        if triggering is None:
            return
        last = self._last_published_value.get(key)
        if last is None:
            # first sample seen — record but don't publish
            self._last_published_value[key] = triggering
            return
        if triggering == last:
            return
        if self._publish_if_ready(entry):
            self._one_change_fired[key] = True

    def _extract_first_value(self, entry: MappingEntry) -> float | None:
        sv = self._registry.get(entry.samples[0].signal_id)
        return sv.value if sv is not None else None

    def _publish_if_ready(self, entry: MappingEntry) -> bool:
        event = self._builder.build(entry, self._registry)
        if event is None:
            return False
        self._bus.publish(event)
        return True
