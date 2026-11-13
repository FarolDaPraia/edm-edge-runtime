# adapter/tests/test_config.py

"""Schema-Level Tests für MappingEntry / MappingSample (EE-07-F1-US1).

Deckt AC1–AC10 der User Story ab:
- AC1/AC2: Strukturelle Schema-Definition (extra=forbid, Felder, Defaults)
- AC3:     samples >= 1
- AC5:     Reserved-Keys-Validator (value/unit/timestamp)
- AC6–AC10: Test-Suite
"""

from __future__ import annotations

import pytest
from adapter.config import JsonSignalEntry, MappingEntry, MappingSample, ModbusSignalEntry
from core.signals.enums import AggregationStrategy, BehaviorType
from pydantic import ValidationError


def _valid_sample_dict() -> dict:
    return {"signal_id": "voltage_L1", "static_fields": {"phase": "L1"}}


def _valid_entry_dict() -> dict:
    return {
        "edm_event": "VoltageMeasured",
        "samples": [_valid_sample_dict()],
        "behavior": "HIGH_FREQ_1S",
    }


# --- AC6: gültiges Dict validiert ----------------------------------------


def test_valid_mapping_entry_validates() -> None:
    entry = MappingEntry.model_validate(_valid_entry_dict())
    assert entry.edm_event == "VoltageMeasured"
    assert len(entry.samples) == 1
    assert entry.behavior is BehaviorType.HIGH_FREQ_1S
    assert entry.strategy is AggregationStrategy.ATOMIC_SNAPSHOT
    assert entry.static_fields == {}


def test_valid_mapping_sample_default_static_fields() -> None:
    sample = MappingSample.model_validate({"signal_id": "voltage_L1"})
    assert sample.static_fields == {}


# --- AC7: leere samples-Liste ---------------------------------------------


def test_samples_empty_list_rejected() -> None:
    payload = _valid_entry_dict()
    payload["samples"] = []
    with pytest.raises(ValidationError) as exc:
        MappingEntry.model_validate(payload)
    assert "at least one" in str(exc.value).lower()


# --- AC5 + AC8: Reserved-Keys-Validator (value/unit/timestamp) ------------


@pytest.mark.parametrize("reserved_key", ["value", "unit", "timestamp"])
def test_reserved_key_in_sample_static_fields_rejected(reserved_key: str) -> None:
    with pytest.raises(ValidationError) as exc:
        MappingSample.model_validate(
            {"signal_id": "voltage_L1", "static_fields": {reserved_key: "foo"}}
        )
    msg = str(exc.value)
    assert reserved_key in msg
    assert "Reserved" in msg


# --- AC9: BehaviorType-Enum-Check via Pydantic ----------------------------


def test_invalid_behavior_rejected() -> None:
    payload = _valid_entry_dict()
    payload["behavior"] = "INVALID_BEHAVIOR"
    with pytest.raises(ValidationError):
        MappingEntry.model_validate(payload)


def test_invalid_strategy_rejected() -> None:
    payload = _valid_entry_dict()
    payload["strategy"] = "rolling_window"
    with pytest.raises(ValidationError):
        MappingEntry.model_validate(payload)


# --- AC10: extra="forbid" greift ------------------------------------------


def test_extra_field_in_mapping_entry_rejected() -> None:
    payload = _valid_entry_dict()
    payload["unexpected"] = "value"
    with pytest.raises(ValidationError):
        MappingEntry.model_validate(payload)


def test_extra_field_in_mapping_sample_rejected() -> None:
    bad_sample = _valid_sample_dict()
    bad_sample["unexpected"] = "value"
    payload = _valid_entry_dict()
    payload["samples"] = [bad_sample]
    with pytest.raises(ValidationError):
        MappingEntry.model_validate(payload)


# --- AC1/AC2 strukturelle Defaults ----------------------------------------


def test_strategy_default_is_atomic_snapshot() -> None:
    entry = MappingEntry.model_validate(_valid_entry_dict())
    assert entry.strategy == AggregationStrategy.ATOMIC_SNAPSHOT


def test_event_static_fields_supports_arbitrary_values() -> None:
    payload = _valid_entry_dict()
    payload["static_fields"] = {"direction": "IMPORT", "priority": 1}
    entry = MappingEntry.model_validate(payload)
    assert entry.static_fields == {"direction": "IMPORT", "priority": 1}


# === EE-07-F1-US2 — SignalEntry.unit + JsonSignalEntry ====================


def _valid_json_signal_dict() -> dict:
    return {"id": "voltage_L1", "vendor_signal": "$.MT631.Volt_p1", "unit": "V"}


# AC4: gültiges JSON-Signal-Dict validiert
def test_valid_json_signal_validates() -> None:
    sig = JsonSignalEntry.model_validate(_valid_json_signal_dict())
    assert sig.id == "voltage_L1"
    assert sig.unit == "V"


# AC5: fehlendes unit wirft ValidationError
def test_json_signal_missing_unit_rejected() -> None:
    payload = _valid_json_signal_dict()
    del payload["unit"]
    with pytest.raises(ValidationError):
        JsonSignalEntry.model_validate(payload)


# AC6: leeres unit wirft ValidationError (min_length=1)
def test_json_signal_empty_unit_rejected() -> None:
    payload = _valid_json_signal_dict()
    payload["unit"] = ""
    with pytest.raises(ValidationError):
        JsonSignalEntry.model_validate(payload)


# AC9: extra="forbid" greift bei JsonSignalEntry
def test_json_signal_extra_field_rejected() -> None:
    payload = _valid_json_signal_dict()
    payload["unexpected"] = "value"
    with pytest.raises(ValidationError):
        JsonSignalEntry.model_validate(payload)


# AC3: ModbusSignalEntry erbt unit, behält bisherige Felder
def test_modbus_signal_inherits_unit() -> None:
    sig = ModbusSignalEntry.model_validate(
        {
            "id": "active_power",
            "vendor_signal": "40083",
            "unit": "kW",
            "register_type": "input",
            "address": 40083,
            "data_type": "FLOAT32",
            "word_order": "CDAB",
            "scale_factor": 0.1,
        }
    )
    assert sig.unit == "kW"
    assert sig.scale_factor == 0.1
    assert sig.word_order == "CDAB"


def test_modbus_signal_missing_unit_rejected() -> None:
    with pytest.raises(ValidationError):
        ModbusSignalEntry.model_validate(
            {
                "vendor_signal": "40083",
                "register_type": "input",
                "address": 40083,
                "data_type": "FLOAT32",
            }
        )
