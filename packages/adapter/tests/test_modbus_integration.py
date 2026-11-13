"""EE-06-F5 integration tests against pymodbus TCP simulator."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from adapter.ingest.factory import build_ingest
from adapter.ingest.format.modbus import ModbusFormatSource
from adapter.ingest.transport.modbus_tcp import ModbusTcpTransport

# `modbus_simulator` fixture is auto-loaded via tests/conftest.py


def _adapter_config(port: int, address: int = 100) -> dict[str, Any]:
    """F5-US2 — minimal Modbus adapter config pointing at the simulator port."""
    return {
        "adapter": {"id": "sim-adapter"},
        "hardware": {
            "transport": {
                "type": "modbus_tcp",
                "host": "localhost",
                "port": port,
                "unit_id": 1,
                "poll_interval_seconds": 1.0,
                "read_timeout_seconds": 1.0,
                "max_reconnect_interval_seconds": 1,
                "max_gap": 5,
            },
            "format": {"type": "modbus_registers"},
        },
        "domain_config": {"domain": "pv"},
        "monitoring": {"drift_threshold_seconds": 60},
        "signals": [
            {
                "id": "active_power",
                "vendor_signal": str(address),
                "register_type": "holding",
                "address": address,
                "data_type": "FLOAT32",
                "word_order": "ABCD",
                "scale_factor": 0.1,
            }
        ],
        "mapping": [
            {
                "signal_id": "active_power",
                "edm_signal": "ActivePowerMeasured",
                "unit": "kW",
                "behavior": "HIGH_FREQ_1S",
            }
        ],
    }


# --- F5-US2 — Happy path ---------------------------------------------------


async def test_happy_path_emits_decoded_sample(
    modbus_simulator: Any,
) -> None:
    """Full path: simulator → transport → format → RawSignalSample on the bus."""
    holding = [0] * 200
    holding[100] = 0x4170  # IEEE-754 0x41700000 = 15.0
    holding[101] = 0x0000
    port = await modbus_simulator.start(holding=holding)

    transport, fmt = build_ingest(_adapter_config(port))
    assert isinstance(transport, ModbusTcpTransport)
    assert isinstance(fmt, ModbusFormatSource)

    samples: list[Any] = []

    async def emit(frame: bytes) -> None:
        for sample in fmt.parse(frame):
            samples.append(sample)

    transport.on_raw_message(emit)
    await transport.start()
    try:
        for _ in range(60):
            if samples:
                break
            await asyncio.sleep(0.05)
    finally:
        await transport.stop()

    assert samples, "expected at least one sample from simulator"
    sample = samples[0]
    assert sample.source_id == "active_power"
    assert sample.signal_path == "100"
    # 15.0 raw * scale_factor 0.1 = 1.5
    assert sample.raw_value == pytest.approx(1.5)


# --- F5-US3 — Error paths --------------------------------------------------


async def test_connection_loss_to_dead_endpoint_emits_event(
    modbus_simulator: Any,
) -> None:
    """Pointing the adapter at an unused port surfaces a ConnectionLost event."""
    # Use a port we know is closed (start a sim and immediately shut it down).
    port = await modbus_simulator.start()
    await modbus_simulator.shutdown()

    cfg = _adapter_config(port)
    events: list[Any] = []
    transport, fmt = build_ingest(cfg)
    transport._monitoring_sink = events.append  # type: ignore[attr-defined]

    async def emit(frame: bytes) -> None:
        fmt.parse(frame)

    transport.on_raw_message(emit)
    await transport.start()
    try:
        for _ in range(40):
            if any(
                e.event_name in ("Monitoring.ModbusConnectionLost", "Monitoring.ModbusReadError")
                for e in events
            ):
                break
            await asyncio.sleep(0.1)
    finally:
        await transport.stop()

    assert any(e.event_name == "Monitoring.ModbusConnectionLost" for e in events), (
        f"expected ConnectionLost, got {[e.event_name for e in events]}"
    )


async def test_read_error_when_address_out_of_range(
    modbus_simulator: Any,
) -> None:
    """Reading beyond the simulator's data block raises ExceptionResponse →
    Monitoring.ModbusReadError surfaces and the adapter keeps polling."""
    port = await modbus_simulator.start(size=200)
    cfg = _adapter_config(port, address=500)  # past the 200-register block

    events: list[Any] = []
    transport, fmt = build_ingest(cfg)
    transport._monitoring_sink = events.append  # type: ignore[attr-defined]

    async def emit(frame: bytes) -> None:
        fmt.parse(frame)

    transport.on_raw_message(emit)
    await transport.start()
    try:
        for _ in range(40):
            if any(e.event_name == "Monitoring.ModbusReadError" for e in events):
                break
            await asyncio.sleep(0.1)
    finally:
        await transport.stop()

    err_events = [e for e in events if e.event_name == "Monitoring.ModbusReadError"]
    assert err_events, f"expected ModbusReadError, got {[e.event_name for e in events]}"
    assert err_events[0].payload["register_address"] == 500
