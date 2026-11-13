"""MappingEngine self-consistency validation tests (EE-07-F6-US1).

Covers AC1–AC10:
- AC1 (Rule 1) signal_id uniqueness
- AC2 (Rule 2) mapping → signals FK check
- AC3 (Rule 3) orphan signals
- AC4 (Rule 4) double-trigger guard (signal_id in two events)
- AC5 (Rule 9) empty signals[] / mapping[]
- AC6 collect-all multi-line ValueError, deterministic order
- AC7 auto-validate in __init__
- AC9 positive + negative case per rule
- AC10 successful validation → resolve() callable
"""

from __future__ import annotations

import pytest
from adapter.config import MappingEntry
from adapter.normalize.mapping_engine import MappingEngine


def _signal(sid: str, vendor: str = "$.x", unit: str = "V") -> dict:
    return {"id": sid, "vendor_signal": vendor, "unit": unit}


def _entry(event: str, signal_ids: list[str], behavior: str = "HIGH_FREQ_1S") -> MappingEntry:
    return MappingEntry.model_validate(
        {
            "edm_event": event,
            "samples": [{"signal_id": sid} for sid in signal_ids],
            "behavior": behavior,
        }
    )


# --- AC9 positive cases ---------------------------------------------------


def test_valid_config_validates_without_error() -> None:
    engine = MappingEngine(
        signals=[_signal("voltage_L1"), _signal("voltage_L2")],
        mapping=[_entry("VoltageMeasured", ["voltage_L1", "voltage_L2"])],
    )
    # AC10: resolve callable after init
    assert engine.resolve("voltage_L1") == "VoltageMeasured"
    assert engine.resolve("voltage_L2") == "VoltageMeasured"
    assert engine.resolve("unknown") is None


def test_two_signals_same_event_with_distinct_static_fields_allowed() -> None:
    """F1-US3 case: cumulative_energy_import and _export both map to
    CumulativeActiveEnergyRead with different static_fields. Two distinct
    signal_ids → not a Rule 4 violation."""
    engine = MappingEngine(
        signals=[_signal("e_import", unit="kWh"), _signal("e_export", unit="kWh")],
        mapping=[
            MappingEntry.model_validate(
                {
                    "edm_event": "CumulativeActiveEnergyRead",
                    "samples": [{"signal_id": "e_import"}],
                    "behavior": "LOW_FREQ",
                    "static_fields": {"direction": "IMPORT"},
                }
            ),
            MappingEntry.model_validate(
                {
                    "edm_event": "CumulativeActiveEnergyRead",
                    "samples": [{"signal_id": "e_export"}],
                    "behavior": "LOW_FREQ",
                    "static_fields": {"direction": "EXPORT"},
                }
            ),
        ],
    )
    assert engine.resolve("e_import") == "CumulativeActiveEnergyRead"


# --- AC1 / Rule 1 — signal_id uniqueness ---------------------------------


def test_duplicate_signal_id_rejected() -> None:
    with pytest.raises(ValueError, match="Duplicate signal_id: 'voltage_L1'"):
        MappingEngine(
            signals=[_signal("voltage_L1"), _signal("voltage_L1")],
            mapping=[_entry("VoltageMeasured", ["voltage_L1"])],
        )


# --- AC2 / Rule 2 — mapping → signals FK ---------------------------------


def test_orphan_mapping_rejected() -> None:
    with pytest.raises(
        ValueError,
        match=r"Orphan mapping: signal_id 'unknown' in event 'VoltageMeasured'",
    ):
        MappingEngine(
            signals=[_signal("voltage_L1")],
            mapping=[_entry("VoltageMeasured", ["voltage_L1", "unknown"])],
        )


# --- AC3 / Rule 3 — orphan signals ---------------------------------------


def test_orphan_signal_rejected() -> None:
    with pytest.raises(ValueError, match=r"Orphan signal: 'voltage_L4'.*never mapped"):
        MappingEngine(
            signals=[_signal("voltage_L1"), _signal("voltage_L4")],
            mapping=[_entry("VoltageMeasured", ["voltage_L1"])],
        )


# --- AC4 / Rule 4 — double-trigger guard ---------------------------------


def test_signal_mapped_to_two_events_rejected() -> None:
    with pytest.raises(ValueError) as exc:
        MappingEngine(
            signals=[_signal("voltage_L1")],
            mapping=[
                _entry("VoltageMeasured", ["voltage_L1"]),
                _entry("OtherEvent", ["voltage_L1"]),
            ],
        )
    msg = str(exc.value)
    assert "voltage_L1" in msg
    assert "VoltageMeasured" in msg
    assert "OtherEvent" in msg


# --- AC5 / Rule 9 — empty lists ------------------------------------------


def test_empty_signals_rejected() -> None:
    with pytest.raises(ValueError, match=r"signals\[\] must not be empty"):
        MappingEngine(
            signals=[],
            mapping=[_entry("VoltageMeasured", ["voltage_L1"])],
        )


def test_empty_mapping_rejected() -> None:
    with pytest.raises(ValueError, match=r"mapping\[\] must not be empty"):
        MappingEngine(signals=[_signal("voltage_L1")], mapping=[])


# --- AC6 — collect-all multi-line, deterministic ------------------------


def test_collect_all_reports_every_violation_in_one_error() -> None:
    """Three simultaneous violations are all surfaced in one ValueError."""
    with pytest.raises(ValueError) as exc:
        MappingEngine(
            signals=[
                _signal("voltage_L1"),
                _signal("voltage_L1"),  # Rule 1: duplicate
                _signal("orphan_signal"),  # Rule 3: orphan
            ],
            mapping=[
                _entry("VoltageMeasured", ["voltage_L1", "missing_id"])
                # Rule 2: missing_id is orphan in mapping
            ],
        )
    msg = str(exc.value)
    assert "Duplicate signal_id: 'voltage_L1'" in msg
    assert "Orphan mapping: signal_id 'missing_id'" in msg
    assert "Orphan signal: 'orphan_signal'" in msg


def test_validation_happens_in_init_not_via_separate_call() -> None:
    """AC7: validate_self_consistency runs automatically during __init__."""
    with pytest.raises(ValueError):
        # No explicit .validate_self_consistency() — error must surface here.
        MappingEngine(signals=[], mapping=[])


# --- AC10 — successful init exposes resolve() ----------------------------


def test_resolve_returns_edm_event_for_known_signal() -> None:
    engine = MappingEngine(
        signals=[_signal("a"), _signal("b")],
        mapping=[
            _entry("EventA", ["a"]),
            _entry("EventB", ["b"]),
        ],
    )
    assert engine.resolve("a") == "EventA"
    assert engine.resolve("b") == "EventB"
    assert engine.resolve("c") is None


# === EE-07-F6-US2 — Unit-Membership =======================================


def test_mixed_known_units_validate() -> None:
    """AC5 positive multi: V/A/W/Hz/deg/kWh all pass."""
    engine = MappingEngine(
        signals=[
            _signal("voltage_L1", unit="V"),
            _signal("current_L1", unit="A"),
            _signal("power_total", unit="W"),
            _signal("frequency", unit="Hz"),
            _signal("angle_L1", unit="deg"),
            _signal("energy_import", unit="kWh"),
        ],
        mapping=[
            _entry("VoltageMeasured", ["voltage_L1"]),
            _entry("CurrentMeasured", ["current_L1"]),
            _entry("TotalActivePowerMeasured", ["power_total"]),
            _entry("FrequencyMeasured", ["frequency"]),
            _entry("PhaseAngleMeasured", ["angle_L1"]),
            MappingEntry.model_validate(
                {
                    "edm_event": "CumulativeActiveEnergyRead",
                    "samples": [{"signal_id": "energy_import"}],
                    "behavior": "LOW_FREQ",
                }
            ),
        ],
    )
    assert engine.resolve("voltage_L1") == "VoltageMeasured"


def test_invalid_unit_rejected_with_diagnostic() -> None:
    """AC5 negative single: 'mV' is not in KNOWN_UNITS."""
    with pytest.raises(ValueError) as exc:
        MappingEngine(
            signals=[_signal("voltage_L1", unit="mV")],
            mapping=[_entry("VoltageMeasured", ["voltage_L1"])],
        )
    msg = str(exc.value)
    assert "Invalid unit 'mV' on signal 'voltage_L1'" in msg
    assert "Must be one of:" in msg
    # Allowed list is sorted-alphabetical and includes the canonical entries.
    assert "V" in msg and "kWh" in msg


def test_two_invalid_units_collected_in_one_error() -> None:
    """AC5 + AC6 collect-all: both unit violations surface in one ValueError."""
    with pytest.raises(ValueError) as exc:
        MappingEngine(
            signals=[
                _signal("voltage_L1", unit="mV"),
                _signal("current_L1", unit="mA"),
            ],
            mapping=[
                _entry("VoltageMeasured", ["voltage_L1"]),
                _entry("CurrentMeasured", ["current_L1"]),
            ],
        )
    msg = str(exc.value)
    assert "Invalid unit 'mV' on signal 'voltage_L1'" in msg
    assert "Invalid unit 'mA' on signal 'current_L1'" in msg


def test_known_units_set_contains_required_bitshake_units() -> None:
    """F1-US3 reads bitShake unit values; KNOWN_UNITS is the SoT for them."""
    from core.signals.units import KNOWN_UNITS

    for unit in {"V", "A", "W", "Hz", "deg", "kWh"}:
        assert unit in KNOWN_UNITS, f"{unit!r} required by bitShake config"
