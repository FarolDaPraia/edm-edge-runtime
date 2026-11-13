"""bitShake config.yaml v2 load smoke test (EE-07-F1-US3).

AC coverage:
- AC1: AdapterConfig.model_validate succeeds on the real config.yaml
- AC2: signals[] count + every signal has id / vendor_signal / unit
- AC3: 8 mapping[] events with the expected sample counts
- AC4: every mapping[] entry carries a BehaviorType + AggregationStrategy
- AC9: behavior values use v2 enum names (HIGH_FREQ_1S / LOW_FREQ)
- AC10: MappingEngine(signals, mapping) initialises without error
"""

from __future__ import annotations

from pathlib import Path

import yaml
from adapter.config import AdapterConfig
from adapter.normalize.mapping_engine import MappingEngine
from core.signals.enums import AggregationStrategy, BehaviorType

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config.yaml"


def _load_yaml() -> dict:
    return yaml.safe_load(CONFIG_PATH.read_text())


# --- AC1 -----------------------------------------------------------------


def test_config_yaml_validates_against_adapter_config_schema() -> None:
    cfg = AdapterConfig.model_validate(_load_yaml())
    assert cfg.adapter.id == "bitShake"
    assert cfg.hardware.transport.type == "mqtt"
    assert cfg.hardware.format.type == "json"


# --- AC2 -----------------------------------------------------------------


def test_signals_have_id_vendor_signal_and_unit() -> None:
    cfg = AdapterConfig.model_validate(_load_yaml())
    assert len(cfg.signals) >= 1
    for sig in cfg.signals:
        assert "id" in sig and isinstance(sig["id"], str) and sig["id"]
        assert sig.get("vendor_signal")
        assert sig.get("unit")


# --- AC3 -----------------------------------------------------------------


def test_eight_event_mappings_with_expected_sample_counts() -> None:
    cfg = AdapterConfig.model_validate(_load_yaml())
    assert len(cfg.mapping) == 8

    counts: dict[str, list[int]] = {}
    for entry in cfg.mapping:
        counts.setdefault(entry.edm_event, []).append(len(entry.samples))

    assert counts["VoltageMeasured"] == [3]
    assert counts["CurrentMeasured"] == [3]
    assert counts["TotalActivePowerMeasured"] == [1]
    assert counts["PhaseActivePowerMeasured"] == [3]
    assert counts["FrequencyMeasured"] == [1]
    assert counts["PhaseAngleMeasured"] == [5]
    assert counts["CumulativeActiveEnergyRead"] == [1, 1]


def test_cumulative_energy_has_import_and_export_static_fields() -> None:
    cfg = AdapterConfig.model_validate(_load_yaml())
    energy_entries = [e for e in cfg.mapping if e.edm_event == "CumulativeActiveEnergyRead"]
    directions = sorted(e.static_fields.get("direction") for e in energy_entries)
    assert directions == ["EXPORT", "IMPORT"]


# --- AC4 + AC9 -----------------------------------------------------------


def test_every_mapping_entry_uses_v2_behavior_and_strategy_enums() -> None:
    cfg = AdapterConfig.model_validate(_load_yaml())
    for entry in cfg.mapping:
        assert isinstance(entry.behavior, BehaviorType)
        assert entry.strategy is AggregationStrategy.ATOMIC_SNAPSHOT
    behaviors = {e.behavior for e in cfg.mapping}
    assert BehaviorType.HIGH_FREQ_1S in behaviors
    assert BehaviorType.LOW_FREQ in behaviors


# --- AC10 ----------------------------------------------------------------


def test_mapping_engine_initialises_against_real_config() -> None:
    cfg = AdapterConfig.model_validate(_load_yaml())
    engine = MappingEngine(signals=cfg.signals, mapping=cfg.mapping)
    # spot-check a few signal_ids round-trip through the lookup
    assert engine.resolve("voltage_L1") == "VoltageMeasured"
    assert engine.resolve("frequency") == "FrequencyMeasured"
    assert engine.resolve("cumulative_active_energy_import") == "CumulativeActiveEnergyRead"
    assert engine.resolve("cumulative_active_energy_export") == "CumulativeActiveEnergyRead"
