"""EE-06-F1 Modbus TCP Transport unit tests."""

from __future__ import annotations

import asyncio
import struct
from typing import Any

import pytest
from adapter.ingest.transport.base import TransportSource
from adapter.ingest.transport.modbus_tcp import (
    ModbusTcpTransport,
    RegisterBlock,
    group_signals_into_blocks,
    parse_frame_header,
    serialize_frame,
)


def test_transport_source_is_abstract() -> None:
    """F1-US1 AC6 — direct instantiation forbidden."""
    with pytest.raises(TypeError):
        TransportSource()  # type: ignore[abstract]


def test_serialize_frame_layout() -> None:
    """F1-US2 AC4 — wire format [2B address][2B count][n*2B values]."""
    frame = serialize_frame(40083, 2, [0x4170, 0xCCCD])
    assert frame == struct.pack(">HHHH", 40083, 2, 0x4170, 0xCCCD)
    assert parse_frame_header(frame) == (40083, 2)


def test_serialize_frame_truncates_count_to_actual() -> None:
    frame = serialize_frame(100, 5, [1, 2, 3])
    address, count = parse_frame_header(frame)
    assert (address, count) == (100, 3)


def test_group_signals_merges_contiguous_block() -> None:
    """F1-US2 AC3 — contiguous addresses merged into one block."""
    signals = [
        {"register_type": "holding", "address": 100, "data_type": "UINT16"},
        {"register_type": "holding", "address": 101, "data_type": "UINT16"},
        {"register_type": "holding", "address": 102, "data_type": "FLOAT32"},
    ]
    assert group_signals_into_blocks(signals, max_gap=5) == [
        RegisterBlock(register_type="holding", address=100, count=4)
    ]


def test_group_signals_respects_max_gap() -> None:
    signals = [
        {"register_type": "holding", "address": 100, "data_type": "UINT16"},
        {"register_type": "holding", "address": 200, "data_type": "UINT16"},
    ]
    blocks = group_signals_into_blocks(signals, max_gap=5)
    assert blocks == [
        RegisterBlock(register_type="holding", address=100, count=1),
        RegisterBlock(register_type="holding", address=200, count=1),
    ]


def test_group_signals_separates_holding_and_input() -> None:
    signals = [
        {"register_type": "holding", "address": 100, "data_type": "UINT16"},
        {"register_type": "input", "address": 100, "data_type": "UINT16"},
    ]
    blocks = group_signals_into_blocks(signals, max_gap=5)
    assert {(b.register_type, b.address, b.count) for b in blocks} == {
        ("holding", 100, 1),
        ("input", 100, 1),
    }


def test_group_signals_rejects_unknown_data_type() -> None:
    signals = [{"register_type": "holding", "address": 1, "data_type": "FLOAT64"}]
    with pytest.raises(ValueError, match="unsupported data_type"):
        group_signals_into_blocks(signals)


class _FakeResponse:
    def __init__(self, registers: list[int]) -> None:
        self.registers = registers

    def isError(self) -> bool:
        return False


class _FakeClient:
    """Stand-in for AsyncModbusTcpClient used by the F1-US3 client_factory hook."""

    def __init__(self, registers: list[int]) -> None:
        self._registers = registers
        self.connected = False
        self.read_calls: list[tuple[str, int, int, int]] = []

    async def connect(self) -> None:
        self.connected = True

    async def close(self) -> None:
        self.connected = False

    async def read_holding_registers(
        self, address: int, *, count: int, slave: int
    ) -> _FakeResponse:
        self.read_calls.append(("holding", address, count, slave))
        return _FakeResponse(self._registers[:count])

    async def read_input_registers(self, address: int, *, count: int, slave: int) -> _FakeResponse:
        self.read_calls.append(("input", address, count, slave))
        return _FakeResponse(self._registers[:count])


async def test_start_emits_frames_via_callback() -> None:
    """F1-US1 AC7 + F1-US2 AC4 + F1-US3 AC4 — full path with mock client."""
    client = _FakeClient(registers=[0x1234, 0x5678])
    received: list[bytes] = []

    async def callback(frame: bytes) -> None:
        received.append(frame)

    transport = ModbusTcpTransport(
        host="127.0.0.1",
        port=5020,
        unit_id=7,
        poll_interval_seconds=0.05,
        register_blocks=[RegisterBlock("holding", 100, 2)],
        client_factory=lambda host, port: client,
    )
    transport.on_raw_message(callback)

    await transport.start()
    await asyncio.sleep(0.15)
    await transport.stop()

    assert client.connected is False, "stop() must close the client"
    assert len(received) >= 1
    assert received[0] == struct.pack(">HHHH", 100, 2, 0x1234, 0x5678)
    rtype, addr, count, slave = client.read_calls[0]
    assert (rtype, addr, count, slave) == ("holding", 100, 2, 7)


async def test_stop_cancels_poll_task_cleanly() -> None:
    """F1-US1 AC4 + F1-US2 AC5 — stop() leaves no pending task."""
    client = _FakeClient(registers=[0])

    transport = ModbusTcpTransport(
        host="127.0.0.1",
        register_blocks=[RegisterBlock("holding", 0, 1)],
        poll_interval_seconds=10.0,
        client_factory=lambda host, port: client,
    )
    await transport.start()
    await transport.stop()
    # No background tasks should leak.
    pending = [t for t in asyncio.all_tasks() if t is not asyncio.current_task() and not t.done()]
    assert pending == []


async def test_input_register_block_routes_to_input_read() -> None:
    """F1-US2 AC3 — register_type drives function-code selection."""
    client = _FakeClient(registers=[0xAAAA])

    async def cb(_frame: bytes) -> None: ...

    transport = ModbusTcpTransport(
        host="127.0.0.1",
        register_blocks=[RegisterBlock("input", 50, 1)],
        poll_interval_seconds=0.05,
        client_factory=lambda host, port: client,
    )
    transport.on_raw_message(cb)
    await transport.start()
    await asyncio.sleep(0.07)
    await transport.stop()

    assert client.read_calls
    assert client.read_calls[0][0] == "input"


async def test_default_client_factory_imports_pymodbus() -> None:
    """F1-US3 AC2 — the default factory wires AsyncModbusTcpClient lazily."""
    transport = ModbusTcpTransport(host="127.0.0.1")
    client: Any = transport._client_factory("127.0.0.1", 502)
    assert client.__class__.__name__ == "AsyncModbusTcpClient"
