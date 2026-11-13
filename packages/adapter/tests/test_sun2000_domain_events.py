"""EE-10-F3-US4 — End-to-end PV DomainEvents on the EventBus.

Wires the YAML-driven `mapping[]` entries through SignalRegistry +
BehaviorEngine + PvDomainEventMapper + EventBus to verify a
``running → fault`` status transition (with ``fault_code = 2``) produces both
``DeviceStatusChanged`` and ``FaultDetected`` on the bus.

The simulator (F1) cannot mutate its registers post-start under pymodbus 3.13:
``ModbusDeviceContext`` deep-copies the legacy-block data into an internal
``SimDevice`` whose buffer is not exposed for runtime updates. This is the
F1-US6 tech-debt slated for the EE-06-F5 SimData/SimDevice migration. F2-US6
already covers the live transport+format read path against the simulator;
F3-US4 focuses on the FLANK → DomainEvent → EventBus contract using the
production wiring (YAML → MappingEntry → engine → mapper).
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml
from adapter.behavior.engine import BehaviorEngine
from adapter.behavior.event_builder import EventBuilder
from adapter.config import AdapterConfig, MappingEntry
from adapter.normalize.pv_mapper import (
    SIGNAL_DEVICE_STATUS,
    SIGNAL_FAULT_CODE,
    PvDomainEventMapper,
)
from adapter.normalize.signal_registry import SignalRegistry, SignalValue
from core.events import EDMEvent, EventSubscription, MiniApp
from core.models.pv_events import DeviceStatusChanged, FaultDetected
from event_bus import EventBus

ADAPTER_YAML = Path(__file__).resolve().parents[2] / "adapter" / "adapters" / "sun2000.yaml"

# SUN2000MA Issue 08, Table 3-2 register codes — must match pv_mapper.
STATUS_RUNNING = 0x0200
STATUS_FAULT = 0x0808


def _load_yaml() -> dict[str, Any]:
    with ADAPTER_YAML.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


class _CapturingApp:
    def __init__(self, event_names: list[str]) -> None:
        self.name = "capture"
        self.subscriptions = [EventSubscription(n) for n in event_names]
        self.received: list[EDMEvent] = []

    async def on_event(self, event: EDMEvent) -> None:
        self.received.append(event)


class _StaticSubscribers:
    def __init__(self, apps: list[MiniApp]) -> None:
        self._apps = apps

    def get_subscribers(self, event_name: str) -> list[MiniApp]:
        return [a for a in self._apps if any(s.event_name == event_name for s in a.subscriptions)]


def _wire_engine() -> tuple[BehaviorEngine, SignalRegistry, _CapturingApp, EventBus]:
    """Build the production wiring from sun2000.yaml: mapping → engine + mapper."""
    cfg = _load_yaml()
    AdapterConfig(**cfg)  # Pydantic validation surfaces here, not as a side effect.
    mapping_entries: list[MappingEntry] = [MappingEntry(**m) for m in cfg["mapping"]]

    registry = SignalRegistry()
    builder = EventBuilder(adapter_id=cfg["adapter"]["id"], signals=[])
    app = _CapturingApp(["DeviceStatusChanged", "FaultDetected"])
    bus = EventBus(_StaticSubscribers([app]))
    engine = BehaviorEngine(
        mapping_entries,
        registry,
        builder,
        bus,
        domain_event_mapper=PvDomainEventMapper(),
    )
    return engine, registry, app, bus


def _push(registry: SignalRegistry, engine: BehaviorEngine, signal_id: str, value: float) -> None:
    registry.update(signal_id, SignalValue(value, datetime.now(tz=UTC)))
    engine.on_signal_update(signal_id)


@pytest.mark.asyncio
async def test_running_to_fault_emits_both_domain_events() -> None:
    """US4-AC1+AC2+AC4: status transition + non-zero fault code → both events."""
    engine, registry, app, bus = _wire_engine()
    await bus.start()
    try:
        # Seed initial state — FLANK records but emits nothing for the first poll.
        _push(registry, engine, SIGNAL_DEVICE_STATUS, STATUS_RUNNING)
        _push(registry, engine, SIGNAL_FAULT_CODE, 0.0)
        await asyncio.sleep(0.02)

        # Status transition + fault arrival.
        _push(registry, engine, SIGNAL_DEVICE_STATUS, STATUS_FAULT)
        _push(registry, engine, SIGNAL_FAULT_CODE, 2.0)
        # Drain the bus so subscribers run.
        for _ in range(20):
            if len(app.received) >= 2:
                break
            await asyncio.sleep(0.05)
    finally:
        await bus.stop()

    received_names = [e.event_name for e in app.received]
    assert "DeviceStatusChanged" in received_names
    assert "FaultDetected" in received_names

    status_events = [e for e in app.received if isinstance(e, DeviceStatusChanged)]
    fault_events = [e for e in app.received if isinstance(e, FaultDetected)]

    assert status_events, "no DeviceStatusChanged event"
    assert status_events[-1].status.value == "fault"
    assert status_events[-1].previous_status is not None
    assert status_events[-1].previous_status.value == "running"

    assert fault_events, "no FaultDetected event"
    assert fault_events[-1].fault_code == 2
    assert fault_events[-1].fault_description == "Grid undervoltage"


@pytest.mark.asyncio
async def test_fault_clear_does_not_emit_event() -> None:
    """US2-AC4: fault_code transitioning back to 0 emits nothing."""
    engine, registry, app, bus = _wire_engine()
    await bus.start()
    try:
        _push(registry, engine, SIGNAL_FAULT_CODE, 0.0)  # initial
        _push(registry, engine, SIGNAL_FAULT_CODE, 7.0)  # → FaultDetected
        for _ in range(10):
            if len(app.received) >= 1:
                break
            await asyncio.sleep(0.05)
        baseline = list(app.received)

        _push(registry, engine, SIGNAL_FAULT_CODE, 0.0)  # clear → no event
        await asyncio.sleep(0.1)
    finally:
        await bus.stop()

    # Exactly one FaultDetected (the 0→7 transition); the clear does not add.
    assert app.received == baseline
    fault_events = [e for e in app.received if isinstance(e, FaultDetected)]
    assert len(fault_events) == 1
    assert fault_events[0].fault_code == 7


@pytest.mark.asyncio
async def test_yaml_mapping_routes_pv_signals_through_mapper() -> None:
    """US4: the YAML-derived mapping[] entries trigger the PV mapper, not the
    EventBuilder MeasurementEvent path."""
    engine, registry, app, bus = _wire_engine()
    await bus.start()
    try:
        _push(registry, engine, SIGNAL_DEVICE_STATUS, STATUS_RUNNING)
        _push(registry, engine, SIGNAL_DEVICE_STATUS, STATUS_FAULT)
        for _ in range(10):
            if app.received:
                break
            await asyncio.sleep(0.05)
    finally:
        await bus.stop()

    assert app.received
    # No MeasurementEvent leaked through the FLANK branch.
    from core.models.measurement import MeasurementEvent

    assert all(not isinstance(e, MeasurementEvent) for e in app.received)
