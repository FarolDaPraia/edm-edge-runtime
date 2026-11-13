# adapter/ingest/factory.py

"""Factory: erzeugt Transport+Format-Kombination aus Config (EE-02-F1-US4).

Beispiel-Config (legacy MQTT):

    transport:
      type: mqtt
      broker: ...
      port: 8883
      topic: ot/...
    format:
      type: ot_json

Modbus TCP (EE-06-F4-US1):

    transport:
      type: modbus_tcp
      host: 192.168.1.10
      port: 502
      unit_id: 1
    format:
      type: modbus_registers
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from adapter.ingest.format.base import FormatSource
from adapter.ingest.format.json_format import JsonFormat
from adapter.ingest.format.modbus import ModbusFormatSource, coerce_signal_specs
from adapter.ingest.format.ot_json import OtJsonFormat
from adapter.ingest.transport.base import TransportSource
from adapter.ingest.transport.modbus_tcp import (
    ModbusTcpTransport,
    group_signals_into_blocks,
)
from adapter.ingest.transport.mqtt import MqttTransport

TransportBuilder = Callable[[dict[str, Any], dict[str, Any]], TransportSource]
FormatBuilder = Callable[[dict[str, Any], dict[str, Any]], FormatSource]


def _build_mqtt(cfg: dict[str, Any], _full: dict[str, Any]) -> TransportSource:
    return MqttTransport(
        broker=cfg["broker"],
        port=int(cfg["port"]),
        topic=cfg["topic"],
        reconnect_interval=float(cfg.get("reconnect_interval", 5.0)),
    )


def _build_json(_cfg: dict[str, Any], _full: dict[str, Any]) -> FormatSource:
    return JsonFormat()


def _build_ot_json(_cfg: dict[str, Any], _full: dict[str, Any]) -> FormatSource:
    return OtJsonFormat()


def _build_modbus_tcp(cfg: dict[str, Any], full: dict[str, Any]) -> TransportSource:
    """Construct ModbusTcpTransport with register_blocks derived from signals[]."""
    signals = full.get("signals", [])
    blocks = group_signals_into_blocks(signals, max_gap=int(cfg.get("max_gap", 5)))
    return ModbusTcpTransport(
        host=cfg["host"],
        port=int(cfg.get("port", 502)),
        unit_id=int(cfg.get("unit_id", 1)),
        poll_interval_seconds=float(cfg.get("poll_interval_seconds", 5.0)),
        read_timeout_seconds=float(cfg.get("read_timeout_seconds", 3.0)),
        max_reconnect_interval_seconds=int(cfg.get("max_reconnect_interval_seconds", 60)),
        register_blocks=blocks,
        register_base=int(cfg.get("register_base", 0)),
    )


def _build_modbus_format(_cfg: dict[str, Any], full: dict[str, Any]) -> FormatSource:
    """Construct ModbusFormatSource from signals[] + mapping[]."""
    adapter_id = full.get("adapter", {}).get("id", "adapter")
    signals = full.get("signals", [])
    mapping = full.get("mapping", [])
    specs = coerce_signal_specs(signals, adapter_id=adapter_id)
    mapping_signal_ids = [s["signal_id"] for m in mapping for s in m.get("samples", [])]
    return ModbusFormatSource(signals=specs, mapping_signal_ids=mapping_signal_ids)


_TRANSPORTS: dict[str, TransportBuilder] = {
    "mqtt": _build_mqtt,
    "modbus_tcp": _build_modbus_tcp,
}
_FORMATS: dict[str, FormatBuilder] = {
    "json": _build_json,
    "ot_json": _build_ot_json,
    "modbus_registers": _build_modbus_format,
}


def build_ingest(config: dict[str, Any]) -> tuple[TransportSource, FormatSource]:
    """Erzeugt die korrekte Transport+Format Kombination aus Config (EE-02-F1 AC4).

    Accepts either the legacy flat shape (top-level ``transport`` / ``format``)
    or the EE-06 nested shape (``hardware.transport`` / ``hardware.format``).
    """
    if "hardware" in config:
        t_cfg = config["hardware"]["transport"]
        f_cfg = config["hardware"]["format"]
    else:
        t_cfg = config["transport"]
        f_cfg = config["format"]
    try:
        transport_builder = _TRANSPORTS[t_cfg["type"]]
    except KeyError as exc:
        raise ValueError(f"unsupported transport: {t_cfg.get('type')!r}") from exc
    try:
        format_builder = _FORMATS[f_cfg["type"]]
    except KeyError as exc:
        raise ValueError(f"unsupported format: {f_cfg.get('type')!r}") from exc
    transport = transport_builder(t_cfg, config)
    fmt = format_builder(f_cfg, config)
    return transport, fmt


def register_transport(name: str, builder: TransportBuilder) -> None:
    _TRANSPORTS[name] = builder


def register_format(name: str, builder: FormatBuilder) -> None:
    _FORMATS[name] = builder
