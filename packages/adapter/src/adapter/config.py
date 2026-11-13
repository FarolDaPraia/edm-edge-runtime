# adapter/config.py

"""Generic AdapterConfig Pydantic schema (EE-06-F4-US2).

The schema is intentionally protocol-agnostic: ``hardware.transport.type``
and ``hardware.format.type`` drive the factory lookup, and protocol-specific
fields live on subclasses of ``SignalEntry``. New protocols (OPC-UA, CAN, …)
add a new ``XxxSignalEntry`` without touching the top-level shape.
"""

from __future__ import annotations

from typing import Any, Literal

from core.signals.enums import AggregationStrategy, BehaviorType
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_RESERVED_STATIC_FIELD_KEYS: frozenset[str] = frozenset({"value", "unit", "timestamp"})


# --- Top-level building blocks ---------------------------------------------


class AdapterMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    description: str | None = None


class TransportConfig(BaseModel):
    """Generic transport block — extra fields kept for protocol-specific keys."""

    model_config = ConfigDict(extra="allow")

    type: str


class FormatConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    type: str


class HardwareConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transport: TransportConfig
    format: FormatConfig


class DomainConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domain: str
    identification_key: str | None = None
    technical_fields: list[str] = Field(default_factory=list)
    raw_payload_enabled: bool = False


class MonitoringConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    drift_threshold_seconds: int = 60


# --- SignalEntry / MappingEntry --------------------------------------------


class SignalEntry(BaseModel):
    """Protocol-agnostic base. ``extra="allow"`` keeps protocol fields.

    ``unit`` is the technical identity of the raw value and is required on
    every protocol (JSON, Modbus, OPC-UA, …). Unit-membership-validation
    against ``KNOWN_UNITS`` happens in F6-US2.
    """

    model_config = ConfigDict(extra="allow")

    id: str | None = None
    vendor_signal: str
    unit: str = Field(min_length=1)


class JsonSignalEntry(SignalEntry):
    """Signals[] row when ``hardware.format.type == "json"``.

    ``vendor_signal`` is documented as JSONPath here (no Pydantic compile
    check); JSONPath compile validation runs at FormatSource init in F4.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    vendor_signal: str


class MappingSample(BaseModel):
    model_config = ConfigDict(extra="forbid")

    signal_id: str
    static_fields: dict[str, Any] = Field(default_factory=dict)

    @field_validator("static_fields")
    @classmethod
    def _no_reserved_keys(cls, v: dict[str, Any]) -> dict[str, Any]:
        clashes = sorted(_RESERVED_STATIC_FIELD_KEYS & v.keys())
        if clashes:
            raise ValueError(
                f"Reserved key {clashes[0]!r} in MappingSample.static_fields. "
                f"Forbidden: value, unit, timestamp."
            )
        return v


class MappingEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    edm_event: str
    samples: list[MappingSample]
    behavior: BehaviorType
    strategy: AggregationStrategy = AggregationStrategy.ATOMIC_SNAPSHOT
    static_fields: dict[str, Any] = Field(default_factory=dict)

    @field_validator("samples")
    @classmethod
    def _samples_non_empty(cls, v: list[MappingSample]) -> list[MappingSample]:
        if len(v) < 1:
            raise ValueError("MappingEntry.samples must contain at least one MappingSample")
        return v


# --- Modbus-specific schema ------------------------------------------------


class ModbusTcpTransportConfig(BaseModel):
    """Pydantic-validated transport-section for ``type: modbus_tcp``."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["modbus_tcp"] = "modbus_tcp"
    host: str
    port: int = 502
    unit_id: int = 1
    poll_interval_seconds: float = Field(default=5.0, ge=1.0, le=10.0)
    read_timeout_seconds: float = 3.0
    max_reconnect_interval_seconds: int = 60
    max_gap: int = 5
    # EE-10-F2-US1: subtracted from each signal address before the Modbus read.
    # SUN2000 uses a 32000-based register map but pymodbus stores blocks at
    # INT16-safe indices; the YAML keeps the absolute (datasheet) address and
    # the transport offsets it on the wire.
    register_base: int = 0


class ModbusFormatConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["modbus_registers"] = "modbus_registers"


class ModbusSignalEntry(SignalEntry):
    """Signals[] row when ``hardware.format.type == "modbus_registers"``."""

    model_config = ConfigDict(extra="forbid")

    register_type: Literal["holding", "input"]
    address: int
    data_type: Literal["INT16", "UINT16", "INT32", "UINT32", "FLOAT32"]
    word_order: Literal["ABCD", "CDAB", "BADC", "DCBA"] = "ABCD"
    scale_factor: float = 1.0


# --- Top-level AdapterConfig -----------------------------------------------


class AdapterConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    adapter: AdapterMeta
    hardware: HardwareConfig
    domain_config: DomainConfig
    monitoring: MonitoringConfig = MonitoringConfig()
    signals: list[dict[str, Any]]
    mapping: list[MappingEntry]

    @model_validator(mode="after")
    def _signals_non_empty(self) -> AdapterConfig:
        if not self.signals:
            raise ValueError("signals[] must not be empty")
        return self


def parse_modbus_signals(
    signals: list[dict[str, Any]],
) -> list[ModbusSignalEntry]:
    """Validate and coerce raw ``signals[]`` dicts into ``ModbusSignalEntry``."""
    return [ModbusSignalEntry(**row) for row in signals]
