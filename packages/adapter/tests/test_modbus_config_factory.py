"""EE-06-F4 Pydantic schema + factory wiring tests."""

from __future__ import annotations

import pytest
from adapter.config import (
    AdapterConfig,
    ModbusSignalEntry,
    ModbusTcpTransportConfig,
    parse_modbus_signals,
)
from adapter.ingest.factory import build_ingest
from adapter.ingest.format.modbus import ModbusFormatSource
from adapter.ingest.transport.modbus_tcp import ModbusTcpTransport
from pydantic import ValidationError

# --- F4-US2 — schema validation -------------------------------------------


def _valid_modbus_adapter_config() -> dict[str, object]:
    return {
        "adapter": {"id": "pv-demo-01"},
        "hardware": {
            "transport": {"type": "modbus_tcp", "host": "192.168.1.10", "unit_id": 3},
            "format": {"type": "modbus_registers"},
        },
        "domain_config": {"domain": "pv", "identification_key": "register"},
        "monitoring": {"drift_threshold_seconds": 60},
        "signals": [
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
        ],
        "mapping": [
            {
                "edm_event": "ActivePowerMeasured",
                "samples": [{"signal_id": "active_power"}],
                "behavior": "HIGH_FREQ_1S",
            }
        ],
    }


def test_adapter_config_accepts_valid_payload() -> None:
    cfg = AdapterConfig(**_valid_modbus_adapter_config())  # type: ignore[arg-type]
    assert cfg.adapter.id == "pv-demo-01"
    assert cfg.hardware.transport.type == "modbus_tcp"


def test_adapter_config_rejects_extra_top_level_keys() -> None:
    payload = _valid_modbus_adapter_config()
    payload["unexpected"] = True
    with pytest.raises(ValidationError):
        AdapterConfig(**payload)  # type: ignore[arg-type]


def test_adapter_config_rejects_empty_signals() -> None:
    payload = _valid_modbus_adapter_config()
    payload["signals"] = []
    with pytest.raises(ValidationError):
        AdapterConfig(**payload)  # type: ignore[arg-type]


def test_modbus_transport_config_rejects_out_of_range_poll_interval() -> None:
    with pytest.raises(ValidationError):
        ModbusTcpTransportConfig(host="x", poll_interval_seconds=0.5)
    with pytest.raises(ValidationError):
        ModbusTcpTransportConfig(host="x", poll_interval_seconds=11.0)


def test_modbus_signal_entry_rejects_invalid_data_type() -> None:
    with pytest.raises(ValidationError):
        ModbusSignalEntry(
            vendor_signal="x",
            unit="W",
            register_type="holding",
            address=1,
            data_type="FLOAT64",  # type: ignore[arg-type]
        )


def test_modbus_signal_entry_rejects_invalid_word_order() -> None:
    with pytest.raises(ValidationError):
        ModbusSignalEntry(
            vendor_signal="x",
            unit="W",
            register_type="holding",
            address=1,
            data_type="FLOAT32",
            word_order="XXXX",  # type: ignore[arg-type]
        )


def test_modbus_signal_entry_defaults_word_order_and_scale() -> None:
    entry = ModbusSignalEntry(
        vendor_signal="x",
        unit="W",
        register_type="holding",
        address=1,
        data_type="UINT16",
    )
    assert entry.word_order == "ABCD"
    assert entry.scale_factor == 1.0


def test_parse_modbus_signals_validates_each_row() -> None:
    rows = [
        {
            "vendor_signal": "100",
            "unit": "W",
            "register_type": "holding",
            "address": 100,
            "data_type": "UINT16",
        }
    ]
    parsed = parse_modbus_signals(rows)
    assert parsed[0].address == 100


# --- F4-US1 — factory wiring ----------------------------------------------


def test_factory_builds_modbus_transport_and_format() -> None:
    cfg = _valid_modbus_adapter_config()
    transport, fmt = build_ingest(cfg)
    assert isinstance(transport, ModbusTcpTransport)
    assert isinstance(fmt, ModbusFormatSource)


def test_factory_modbus_transport_carries_unit_id_and_blocks() -> None:
    cfg = _valid_modbus_adapter_config()
    transport, _fmt = build_ingest(cfg)
    assert isinstance(transport, ModbusTcpTransport)
    # Internal but stable invariants for the wired-in config.
    assert transport._unit_id == 3
    assert len(transport._register_blocks) == 1


def test_factory_legacy_mqtt_path_still_resolves() -> None:
    """F4-US1 AC4 — registering modbus must not break the existing dispatch.

    Updated by EE-07-F4-US2: MqttTransport is now a concrete aiomqtt-based
    implementation, so construction succeeds. We assert dispatch into the MQTT
    branch by checking the returned transport type.
    """
    from adapter.ingest.transport.mqtt import MqttTransport

    legacy_cfg = {
        "transport": {"type": "mqtt", "broker": "x", "port": 1883, "topic": "t"},
        "format": {"type": "json"},
    }
    transport, _fmt = build_ingest(legacy_cfg)
    assert isinstance(transport, MqttTransport)


def test_factory_rejects_unknown_transport() -> None:
    with pytest.raises(ValueError, match="unsupported transport"):
        build_ingest(
            {
                "transport": {"type": "ghost"},
                "format": {"type": "json"},
            }
        )
