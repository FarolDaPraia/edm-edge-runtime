"""EE-10-F2 — sun2000.yaml self-consistency + simulator integration."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
import yaml
from adapter.config import AdapterConfig
from adapter.ingest.factory import build_ingest
from adapter.ingest.format.modbus import ModbusFormatSource
from adapter.ingest.transport.modbus_tcp import ModbusTcpTransport
from core.utils.value_sample import RawSignalSample
from fixtures.sun2000_simulator import (  # type: ignore[import-not-found]
    Sun2000SimulatorFactory,
    sun2000_simulator,  # noqa: F401  (fixture re-export)
)

ADAPTER_YAML = Path(__file__).resolve().parents[2] / "adapter" / "adapters" / "sun2000.yaml"


def _load_yaml() -> dict[str, Any]:
    with ADAPTER_YAML.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


# --- US5: validate_self_consistency ---------------------------------------


def test_sun2000_yaml_pydantic_validates() -> None:
    """US5-AC1: AdapterConfig accepts the YAML without ValidationError."""
    cfg = _load_yaml()
    AdapterConfig(**cfg)  # raises if invalid


def test_sun2000_yaml_passes_modbus_format_self_consistency() -> None:
    """US5-AC1+AC2+AC3: ModbusFormatSource.__post_init__ runs validate_self_consistency."""
    _transport, fmt = build_ingest(_load_yaml())
    assert isinstance(fmt, ModbusFormatSource)
    # Re-running the validator is idempotent.
    fmt.validate_self_consistency()


def test_sun2000_yaml_no_duplicate_addresses() -> None:
    """US5-AC3: signals[] is free of duplicate (register_type, address) tuples."""
    cfg = _load_yaml()
    pairs = [(s["register_type"], s["address"]) for s in cfg["signals"]]
    assert len(pairs) == len(set(pairs))


def test_sun2000_yaml_signal_ids_unique() -> None:
    cfg = _load_yaml()
    ids = [s["id"] for s in cfg["signals"]]
    assert len(ids) == len(set(ids))


def test_sun2000_yaml_mapping_signal_ids_resolve() -> None:
    """US5-AC2: every mapping[].samples[].signal_id resolves to a signals[] id."""
    cfg = _load_yaml()
    signal_ids = {s["id"] for s in cfg["signals"]}
    mapping_ids = {s["signal_id"] for entry in cfg["mapping"] for s in entry["samples"]}
    missing = mapping_ids - signal_ids
    assert missing == set(), f"orphan mapping signal_ids: {missing}"


# --- US6: integration against simulator -----------------------------------


@pytest.mark.asyncio
async def test_modbus_transport_reads_active_power_with_offset(
    sun2000_simulator: Sun2000SimulatorFactory,  # noqa: F811
) -> None:
    """US1-AC2+AC4 + US6-AC1: register_base offset round-trips a real read."""
    sim = await sun2000_simulator.start(
        status="running",
        peak_kw=15.0,
        hour_provider=lambda: 13.0,
    )

    cfg = _load_yaml()
    cfg["hardware"]["transport"]["host"] = "localhost"
    cfg["hardware"]["transport"]["port"] = sim.port
    cfg["hardware"]["transport"]["poll_interval_seconds"] = 1.0

    transport, fmt = build_ingest(cfg)
    assert isinstance(transport, ModbusTcpTransport)
    assert isinstance(fmt, ModbusFormatSource)

    received: list[RawSignalSample] = []

    async def _on_frame(frame: bytes) -> None:
        received.extend(fmt.parse(frame))

    transport.on_raw_message(_on_frame)
    await transport.start()
    try:
        # Wait for at least one poll cycle to deliver samples.
        for _ in range(60):
            if any(s.signal_path == "32064" for s in received):
                break
            await asyncio.sleep(0.1)
    finally:
        await transport.stop()

    by_path = {s.signal_path: s for s in received}
    assert "32064" in by_path, "active_power_total missing from simulator read"
    # Peak 15 kW at hour 13.0 → expect ≥ 14.5 kW after the 0.001 scale factor.
    active_power_kw = by_path["32064"].raw_value
    assert active_power_kw >= 14.5

    # Status register must also come through, decoded as the running code (0x0200).
    assert "32000" in by_path
    assert by_path["32000"].raw_value == pytest.approx(0x0200, abs=0.5)


@pytest.mark.asyncio
async def test_modbus_transport_60s_smoke_no_errors(
    sun2000_simulator: Sun2000SimulatorFactory,  # noqa: F811
) -> None:
    """US6-AC3: 60 s smoke run yields zero ModbusReadError monitoring events.

    Trimmed to ~5 s in CI: the timing characteristic we care about is
    "no errors across multiple poll cycles", not wallclock duration.
    """
    sim = await sun2000_simulator.start(
        status="running",
        peak_kw=15.0,
        hour_provider=lambda: 13.0,
    )

    cfg = _load_yaml()
    cfg["hardware"]["transport"]["host"] = "localhost"
    cfg["hardware"]["transport"]["port"] = sim.port
    cfg["hardware"]["transport"]["poll_interval_seconds"] = 1.0

    monitoring_events: list[Any] = []

    transport, _fmt = build_ingest(cfg)
    assert isinstance(transport, ModbusTcpTransport)
    transport._monitoring_sink = monitoring_events.append  # type: ignore[attr-defined]
    transport.on_raw_message(lambda _frame: asyncio.sleep(0))
    await transport.start()
    try:
        await asyncio.sleep(5.0)
    finally:
        await transport.stop()

    error_events = [
        e for e in monitoring_events if getattr(e, "event_name", "") == "Monitoring.ModbusReadError"
    ]
    assert error_events == [], f"unexpected ModbusReadError events: {error_events}"
