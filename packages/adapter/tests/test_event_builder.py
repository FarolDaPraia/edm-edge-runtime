"""EE-07-F7-US2 — EventBuilder tests."""

from __future__ import annotations

from datetime import UTC, datetime

from adapter.behavior.event_builder import EventBuilder
from adapter.config import JsonSignalEntry, MappingEntry, MappingSample
from adapter.normalize.signal_registry import SignalRegistry, SignalValue
from core.signals.enums import AggregationStrategy, BehaviorType


def _voltage_mapping() -> MappingEntry:
    return MappingEntry(
        edm_event="VoltageMeasured",
        samples=[
            MappingSample(signal_id="voltage_L1", static_fields={"phase": "L1"}),
            MappingSample(signal_id="voltage_L2", static_fields={"phase": "L2"}),
            MappingSample(signal_id="voltage_L3", static_fields={"phase": "L3"}),
        ],
        behavior=BehaviorType.HIGH_FREQ_1S,
        strategy=AggregationStrategy.ATOMIC_SNAPSHOT,
    )


def _energy_import_mapping() -> MappingEntry:
    return MappingEntry(
        edm_event="CumulativeActiveEnergyRead",
        samples=[MappingSample(signal_id="cumulative_active_energy_import")],
        behavior=BehaviorType.LOW_FREQ,
        static_fields={"direction": "IMPORT"},
    )


def _signals() -> list[JsonSignalEntry]:
    return [
        JsonSignalEntry(id="voltage_L1", vendor_signal="$.MT631.Volt_p1", unit="V"),
        JsonSignalEntry(id="voltage_L2", vendor_signal="$.MT631.Volt_p2", unit="V"),
        JsonSignalEntry(id="voltage_L3", vendor_signal="$.MT631.Volt_p3", unit="V"),
        JsonSignalEntry(
            id="cumulative_active_energy_import", vendor_signal="$.MT631.E_in", unit="kWh"
        ),
    ]


def test_build_voltage_measured_atomic_snapshot() -> None:
    t0 = datetime(2026, 5, 2, 8, 30, 0, tzinfo=UTC)
    reg = SignalRegistry()
    reg.update("voltage_L1", SignalValue(230.1, t0))
    reg.update("voltage_L2", SignalValue(229.7, t0))
    reg.update("voltage_L3", SignalValue(231.5, t0))

    builder = EventBuilder(adapter_id="bitShake", signals=_signals())
    event = builder.build(_voltage_mapping(), reg)

    assert event is not None
    assert event.event_name == "VoltageMeasured"
    assert event.received_at == t0
    assert event.source_adapter_id == "bitShake"
    assert len(event.samples) == 3
    assert event.samples[0].value == 230.1
    assert event.samples[0].unit == "V"
    assert event.samples[0].phase == "L1"
    assert event.samples[0].timestamp == t0
    # All samples share the same received_at (atomic_snapshot).
    assert {s.timestamp for s in event.samples} == {t0}


def test_build_returns_none_on_missing_signal() -> None:
    t0 = datetime(2026, 5, 2, 8, 30, 0, tzinfo=UTC)
    reg = SignalRegistry()
    reg.update("voltage_L1", SignalValue(230.1, t0))
    # voltage_L2, voltage_L3 missing
    builder = EventBuilder(adapter_id="bitShake", signals=_signals())
    assert builder.build(_voltage_mapping(), reg) is None


def test_event_static_fields_carry_direction_for_energy_import() -> None:
    t0 = datetime(2026, 5, 2, 8, 30, 0, tzinfo=UTC)
    reg = SignalRegistry()
    reg.update("cumulative_active_energy_import", SignalValue(123.4, t0))

    builder = EventBuilder(adapter_id="bitShake", signals=_signals())
    event = builder.build(_energy_import_mapping(), reg)

    assert event is not None
    assert event.event_name == "CumulativeActiveEnergyRead"
    assert event.static_fields == {"direction": "IMPORT"}
    # `direction` lives on Event-level — not in Sample.extras / Sample.phase
    assert event.samples[0].phase is None
    assert event.samples[0].extras == {}


def test_phase_lifted_from_static_fields_to_sample() -> None:
    t0 = datetime(2026, 5, 2, 8, 30, 0, tzinfo=UTC)
    reg = SignalRegistry()
    reg.update("voltage_L1", SignalValue(230.1, t0))
    reg.update("voltage_L2", SignalValue(229.7, t0))
    reg.update("voltage_L3", SignalValue(231.5, t0))
    builder = EventBuilder(adapter_id="bitShake", signals=_signals())
    event = builder.build(_voltage_mapping(), reg)
    assert event is not None
    phases = {s.phase for s in event.samples}
    assert phases == {"L1", "L2", "L3"}
    # extras shall not contain `phase`
    assert all("phase" not in s.extras for s in event.samples)


def test_build_uses_received_at_from_registry_not_now() -> None:
    """The event's received_at must come from SignalRegistry, not datetime.now()."""
    fixed_t = datetime(2024, 1, 1, 12, 0, 0, tzinfo=UTC)
    reg = SignalRegistry()
    reg.update("voltage_L1", SignalValue(230.1, fixed_t))
    reg.update("voltage_L2", SignalValue(230.2, fixed_t))
    reg.update("voltage_L3", SignalValue(230.3, fixed_t))
    builder = EventBuilder(adapter_id="bitShake", signals=_signals())
    event = builder.build(_voltage_mapping(), reg)
    assert event is not None
    assert event.received_at == fixed_t  # historical time — not "now"
