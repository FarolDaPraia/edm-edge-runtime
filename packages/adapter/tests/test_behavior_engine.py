"""EE-07-F7-US1 + US3 — BehaviorEngine tests, plus EE-10-F2-US4 FLANK.

US1 verifies trigger semantics (HIGH_FREQ_1S timer, LOW_FREQ delta, ONE_CHANGE
one-shot). US3 verifies end-to-end integration BehaviorEngine → EventBuilder →
EventBus.publish. EE-10-F2-US4 implements FLANK with the Initial-State rule
``None → A`` = no event.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest
from adapter.behavior.engine import BehaviorEngine
from adapter.behavior.event_builder import EventBuilder
from adapter.config import JsonSignalEntry, MappingEntry, MappingSample
from adapter.normalize.signal_registry import SignalRegistry, SignalValue
from core.events import EDMEvent, EventSubscription, MiniApp
from core.signals.enums import AggregationStrategy, BehaviorType
from event_bus import EventBus


@dataclass
class _CapturingApp:
    name: str
    subscriptions: list[EventSubscription]
    received: list[EDMEvent] = field(default_factory=list)

    async def on_event(self, event: EDMEvent) -> None:
        self.received.append(event)


class _StaticRegistry:
    def __init__(self, apps: list[MiniApp]) -> None:
        self._apps = apps

    def get_subscribers(self, event_name: str) -> list[MiniApp]:
        return [a for a in self._apps if any(s.event_name == event_name for s in a.subscriptions)]


def _signals() -> list[JsonSignalEntry]:
    return [
        JsonSignalEntry(id="v_L1", vendor_signal="$.x", unit="V"),
        JsonSignalEntry(id="v_L2", vendor_signal="$.x", unit="V"),
        JsonSignalEntry(id="v_L3", vendor_signal="$.x", unit="V"),
        JsonSignalEntry(id="energy", vendor_signal="$.x", unit="kWh"),
        JsonSignalEntry(id="status", vendor_signal="$.x", unit="state"),
    ]


def _voltage_high_freq() -> MappingEntry:
    return MappingEntry(
        edm_event="VoltageMeasured",
        samples=[MappingSample(signal_id=s) for s in ("v_L1", "v_L2", "v_L3")],
        behavior=BehaviorType.HIGH_FREQ_1S,
        strategy=AggregationStrategy.ATOMIC_SNAPSHOT,
    )


def _energy_low_freq() -> MappingEntry:
    return MappingEntry(
        edm_event="CumulativeActiveEnergyRead",
        samples=[MappingSample(signal_id="energy")],
        behavior=BehaviorType.LOW_FREQ,
        static_fields={"direction": "IMPORT"},
    )


def _status_one_change() -> MappingEntry:
    return MappingEntry(
        edm_event="StatusChanged",
        samples=[MappingSample(signal_id="status")],
        behavior=BehaviorType.ONE_CHANGE,
    )


def _flank() -> MappingEntry:
    return MappingEntry(
        edm_event="FlankEvent",
        samples=[MappingSample(signal_id="status")],
        behavior=BehaviorType.FLANK,
    )


def _setup(
    mapping: list[MappingEntry], app_event_names: list[str]
) -> tuple[BehaviorEngine, SignalRegistry, _CapturingApp, EventBus]:
    reg = SignalRegistry()
    builder = EventBuilder(adapter_id="bitShake", signals=_signals())
    app = _CapturingApp(
        name="capture", subscriptions=[EventSubscription(n) for n in app_event_names]
    )
    bus = EventBus(_StaticRegistry([app]))
    engine = BehaviorEngine(mapping, reg, builder, bus)
    return engine, reg, app, bus


@pytest.mark.asyncio
async def test_high_freq_publishes_each_second() -> None:
    engine, reg, app, bus = _setup([_voltage_high_freq()], ["VoltageMeasured"])
    t0 = datetime.now(UTC)
    for sid in ("v_L1", "v_L2", "v_L3"):
        reg.update(sid, SignalValue(230.0, t0))
    await bus.start()
    await engine.start()
    try:
        # First tick after ~1s; allow some slack.
        for _ in range(150):
            if app.received:
                break
            await asyncio.sleep(0.02)
    finally:
        await engine.stop()
        await bus.stop()
    assert len(app.received) >= 1
    assert app.received[0].event_name == "VoltageMeasured"
    assert app.received[0].received_at == t0  # received_at propagated, not "now"


@pytest.mark.asyncio
async def test_low_freq_publishes_only_on_delta_above_threshold() -> None:
    engine, reg, app, bus = _setup([_energy_low_freq()], ["CumulativeActiveEnergyRead"])
    await bus.start()
    try:
        t0 = datetime.now(UTC)
        # Initial value — first sample triggers publish.
        reg.update("energy", SignalValue(100.0, t0))
        engine.on_signal_update("energy")
        await asyncio.sleep(0.05)
        # Sub-threshold change (< 0.1) — NO publish.
        reg.update("energy", SignalValue(100.05, t0))
        engine.on_signal_update("energy")
        await asyncio.sleep(0.05)
        # Above-threshold change — publish.
        reg.update("energy", SignalValue(100.5, t0))
        engine.on_signal_update("energy")
        await asyncio.sleep(0.05)
    finally:
        await bus.stop()
    assert len(app.received) == 2
    assert app.received[0].samples[0].value == 100.0
    assert app.received[1].samples[0].value == 100.5


@pytest.mark.asyncio
async def test_one_change_fires_exactly_once() -> None:
    engine, reg, app, bus = _setup([_status_one_change()], ["StatusChanged"])
    await bus.start()
    try:
        t0 = datetime.now(UTC)
        reg.update("status", SignalValue(0.0, t0))
        engine.on_signal_update("status")
        await asyncio.sleep(0.02)
        # First change — publish once.
        reg.update("status", SignalValue(1.0, t0))
        engine.on_signal_update("status")
        await asyncio.sleep(0.02)
        # Second change — should NOT publish again.
        reg.update("status", SignalValue(0.0, t0))
        engine.on_signal_update("status")
        await asyncio.sleep(0.02)
        # Third change — also no publish.
        reg.update("status", SignalValue(1.0, t0))
        engine.on_signal_update("status")
        await asyncio.sleep(0.02)
    finally:
        await bus.stop()
    assert len(app.received) == 1


@pytest.mark.asyncio
async def test_flank_initial_state_does_not_publish() -> None:
    """EE-10-F2-US4-AC2: ``None → A`` records the value but emits no event."""
    engine, reg, app, bus = _setup([_flank()], ["FlankEvent"])
    await bus.start()
    try:
        reg.update("status", SignalValue(1.0, datetime.now(UTC)))
        engine.on_signal_update("status")
        await asyncio.sleep(0.02)
    finally:
        await bus.stop()
    assert app.received == []


@pytest.mark.asyncio
async def test_flank_publishes_only_on_change() -> None:
    """EE-10-F2-US4-AC1+AC4: ``A → B`` emits, ``B → B`` is silent, ``B → A`` emits."""
    engine, reg, app, bus = _setup([_flank()], ["FlankEvent"])
    t0 = datetime.now(UTC)
    await bus.start()
    try:
        # None → A : no event (initial state).
        reg.update("status", SignalValue(1.0, t0))
        engine.on_signal_update("status")
        await asyncio.sleep(0.02)
        # A → B : event.
        reg.update("status", SignalValue(2.0, t0))
        engine.on_signal_update("status")
        await asyncio.sleep(0.02)
        # B → B : no event.
        reg.update("status", SignalValue(2.0, t0))
        engine.on_signal_update("status")
        await asyncio.sleep(0.02)
        # B → A : event.
        reg.update("status", SignalValue(1.0, t0))
        engine.on_signal_update("status")
        await asyncio.sleep(0.02)
    finally:
        await bus.stop()
    assert len(app.received) == 2


@pytest.mark.asyncio
async def test_flank_with_pv_mapper_publishes_domain_event() -> None:
    """EE-10-F3-US4: a FLANK entry on `device_status` produces a DeviceStatusChanged."""
    from adapter.behavior.engine import BehaviorEngine
    from adapter.normalize.pv_mapper import PvDomainEventMapper
    from core.models.pv_events import DeviceStatusChanged

    pv_signal = JsonSignalEntry(id="device_status", vendor_signal="$.x", unit="state")
    pv_entry = MappingEntry(
        edm_event="DeviceStatusChanged",
        samples=[MappingSample(signal_id="device_status")],
        behavior=BehaviorType.FLANK,
    )
    reg = SignalRegistry()
    builder = EventBuilder(adapter_id="sun2000", signals=[pv_signal])
    app = _CapturingApp(name="capture", subscriptions=[EventSubscription("DeviceStatusChanged")])
    bus = EventBus(_StaticRegistry([app]))
    engine = BehaviorEngine(
        [pv_entry], reg, builder, bus, domain_event_mapper=PvDomainEventMapper()
    )

    t0 = datetime.now(UTC)
    await bus.start()
    try:
        # None → 0x0200: initial state, no event.
        reg.update("device_status", SignalValue(0x0200, t0))
        engine.on_signal_update("device_status")
        await asyncio.sleep(0.02)
        # 0x0200 → 0x0808: fault transition, DeviceStatusChanged should fire.
        reg.update("device_status", SignalValue(0x0808, t0))
        engine.on_signal_update("device_status")
        await asyncio.sleep(0.02)
    finally:
        await bus.stop()

    assert len(app.received) == 1
    event = app.received[0]
    assert isinstance(event, DeviceStatusChanged)
    assert event.event_name == "DeviceStatusChanged"
    assert event.status.value == "fault"
    assert event.previous_status is not None
    assert event.previous_status.value == "running"


@pytest.mark.asyncio
async def test_flank_with_pv_mapper_suppresses_fault_clear() -> None:
    """EE-10-F3-US2-AC4: clearing fault_code (→ 0) emits no event."""
    from adapter.behavior.engine import BehaviorEngine
    from adapter.normalize.pv_mapper import PvDomainEventMapper

    pv_signal = JsonSignalEntry(id="fault_code", vendor_signal="$.x", unit="code")
    pv_entry = MappingEntry(
        edm_event="FaultDetected",
        samples=[MappingSample(signal_id="fault_code")],
        behavior=BehaviorType.FLANK,
    )
    reg = SignalRegistry()
    builder = EventBuilder(adapter_id="sun2000", signals=[pv_signal])
    app = _CapturingApp(name="capture", subscriptions=[EventSubscription("FaultDetected")])
    bus = EventBus(_StaticRegistry([app]))
    engine = BehaviorEngine(
        [pv_entry], reg, builder, bus, domain_event_mapper=PvDomainEventMapper()
    )
    t0 = datetime.now(UTC)
    await bus.start()
    try:
        # None → 0: initial, no event.
        reg.update("fault_code", SignalValue(0.0, t0))
        engine.on_signal_update("fault_code")
        await asyncio.sleep(0.02)
        # 0 → 2: FaultDetected should fire.
        reg.update("fault_code", SignalValue(2.0, t0))
        engine.on_signal_update("fault_code")
        await asyncio.sleep(0.02)
        # 2 → 0: cleared, no event (mapper returns None but state advances).
        reg.update("fault_code", SignalValue(0.0, t0))
        engine.on_signal_update("fault_code")
        await asyncio.sleep(0.02)
    finally:
        await bus.stop()

    received_names = [e.event_name for e in app.received]
    assert received_names == ["FaultDetected"]


@pytest.mark.asyncio
async def test_flank_state_isolated_per_entry() -> None:
    """EE-10-F2-US4-AC3: FLANK state is per MappingEntry — no cross-bleed."""
    other = MappingEntry(
        edm_event="OtherFlank",
        samples=[MappingSample(signal_id="energy")],
        behavior=BehaviorType.FLANK,
    )
    engine, reg, app, bus = _setup([_flank(), other], ["FlankEvent", "OtherFlank"])
    t0 = datetime.now(UTC)
    await bus.start()
    try:
        # Seed both entries' initial state.
        reg.update("status", SignalValue(1.0, t0))
        engine.on_signal_update("status")
        reg.update("energy", SignalValue(100.0, t0))
        engine.on_signal_update("energy")
        await asyncio.sleep(0.02)
        # Change only `status`.
        reg.update("status", SignalValue(2.0, t0))
        engine.on_signal_update("status")
        await asyncio.sleep(0.02)
    finally:
        await bus.stop()
    received_names = [e.event_name for e in app.received]
    assert received_names == ["FlankEvent"]


@pytest.mark.asyncio
async def test_no_publish_when_signal_missing() -> None:
    engine, reg, app, bus = _setup([_voltage_high_freq()], ["VoltageMeasured"])
    # only v_L1 / v_L2 set — v_L3 missing
    t0 = datetime.now(UTC)
    reg.update("v_L1", SignalValue(230.0, t0))
    reg.update("v_L2", SignalValue(230.0, t0))
    await bus.start()
    await engine.start()
    try:
        await asyncio.sleep(1.2)
    finally:
        await engine.stop()
        await bus.stop()
    assert app.received == []


@pytest.mark.asyncio
async def test_integration_end_to_end_received_at_propagates() -> None:
    """F7-US3: VoltageMeasured + CumulativeActiveEnergyRead through full pipeline."""
    fixed_t = datetime(2026, 5, 2, 9, 0, 0, tzinfo=UTC)
    engine, reg, app, bus = _setup(
        [_voltage_high_freq(), _energy_low_freq()],
        ["VoltageMeasured", "CumulativeActiveEnergyRead"],
    )
    for sid in ("v_L1", "v_L2", "v_L3"):
        reg.update(sid, SignalValue(230.0, fixed_t))
    reg.update("energy", SignalValue(123.4, fixed_t))
    engine.on_signal_update("energy")  # LOW_FREQ initial publish
    await bus.start()
    await engine.start()
    try:
        for _ in range(150):
            if any(e.event_name == "VoltageMeasured" for e in app.received):
                break
            await asyncio.sleep(0.02)
    finally:
        await engine.stop()
        await bus.stop()
    voltage_events = [e for e in app.received if e.event_name == "VoltageMeasured"]
    energy_events = [e for e in app.received if e.event_name == "CumulativeActiveEnergyRead"]
    assert voltage_events, "expected at least one VoltageMeasured"
    assert energy_events, "expected at least one CumulativeActiveEnergyRead"
    # Atomic snapshot: all three voltage samples share received_at.
    v0 = voltage_events[0]
    assert v0.received_at == fixed_t
    assert {s.timestamp for s in v0.samples} == {fixed_t}
    # Energy carries direction at event level.
    assert energy_events[0].static_fields == {"direction": "IMPORT"}
    assert energy_events[0].received_at == fixed_t
