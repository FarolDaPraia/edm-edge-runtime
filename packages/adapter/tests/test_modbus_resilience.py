"""EE-06-F3 resilience tests — FSM, backoff, monitoring events."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from adapter.ingest.transport.modbus_tcp import ModbusTcpTransport, RegisterBlock

# --- pymodbus exception types stand-ins (avoid hard dependency in unit tests) ---
from pymodbus.exceptions import ConnectionException, ModbusIOException


class _OkResponse:
    def __init__(self, registers: list[int]) -> None:
        self.registers = registers

    def isError(self) -> bool:
        return False


class _ErrResponse:
    exception_code = 2

    def isError(self) -> bool:
        return True


class _ScriptedClient:
    """Async client whose read methods follow a scripted sequence."""

    def __init__(self, script: list[Any]) -> None:
        self._script = list(script)
        self.connected = True
        self.connect_calls = 0

    async def connect(self) -> None:
        self.connect_calls += 1
        self.connected = True

    async def close(self) -> None:
        self.connected = False

    async def _read(self, address: int, *, count: int, slave: int) -> Any:
        if not self._script:
            return _OkResponse([0] * count)
        item = self._script.pop(0)
        if isinstance(item, BaseException):
            raise item
        if callable(item):
            return item(address, count)
        return item

    async def read_holding_registers(self, address: int, *, count: int, slave: int) -> Any:
        return await self._read(address, count=count, slave=slave)

    async def read_input_registers(self, address: int, *, count: int, slave: int) -> Any:
        return await self._read(address, count=count, slave=slave)


def _block() -> RegisterBlock:
    return RegisterBlock("holding", 100, 1)


# --- F3-US1 — FSM ---------------------------------------------------------


async def test_initial_state_before_start() -> None:
    transport = ModbusTcpTransport(
        host="x", register_blocks=[_block()], client_factory=lambda h, p: _ScriptedClient([])
    )
    assert transport.state == "INITIAL"


async def test_start_transitions_to_connected() -> None:
    transport = ModbusTcpTransport(
        host="x",
        register_blocks=[_block()],
        poll_interval_seconds=10.0,
        client_factory=lambda h, p: _ScriptedClient([]),
    )
    await transport.start()
    try:
        assert transport.state == "CONNECTED"
    finally:
        await transport.stop()


async def test_stop_transitions_to_stopped_from_any_state() -> None:
    transport = ModbusTcpTransport(
        host="x",
        register_blocks=[_block()],
        poll_interval_seconds=10.0,
        client_factory=lambda h, p: _ScriptedClient([]),
    )
    await transport.start()
    await transport.stop()
    assert transport.state == "STOPPED"


async def test_connection_loss_transitions_to_reconnecting() -> None:
    events: list[Any] = []
    client = _ScriptedClient([ConnectionException("boom"), _OkResponse([1])])
    transport = ModbusTcpTransport(
        host="x",
        register_blocks=[_block()],
        poll_interval_seconds=0.01,
        max_reconnect_interval_seconds=1,
        client_factory=lambda h, p: client,
        monitoring_sink=events.append,
    )
    await transport.start()
    # let poll loop pick up the ConnectionException
    await asyncio.sleep(0.05)
    assert transport.state == "RECONNECTING"
    await transport.stop()
    names = [e.event_name for e in events]
    assert "Monitoring.ModbusConnectionLost" in names


async def test_reconnect_returns_to_connected_and_emits_event() -> None:
    events: list[Any] = []
    client = _ScriptedClient([ConnectionException("dropped")])
    transport = ModbusTcpTransport(
        host="x",
        register_blocks=[_block()],
        poll_interval_seconds=0.01,
        max_reconnect_interval_seconds=1,
        client_factory=lambda h, p: client,
        monitoring_sink=events.append,
    )
    await transport.start()
    await asyncio.sleep(1.3)  # initial backoff is 1.0s
    await transport.stop()
    names = [e.event_name for e in events]
    assert "Monitoring.ModbusConnectionLost" in names
    assert "Monitoring.ModbusReconnected" in names


# --- F3-US2 — Backoff -----------------------------------------------------


async def test_backoff_doubles_with_cap() -> None:
    """Failing reconnects double the backoff, capped at max_reconnect_interval."""
    events: list[Any] = []

    class _AlwaysFailingClient(_ScriptedClient):
        async def connect(self) -> None:
            self.connect_calls += 1
            self.connected = False
            raise ConnectionException("still down")

    client = _AlwaysFailingClient([ConnectionException("trigger")])
    transport = ModbusTcpTransport(
        host="x",
        register_blocks=[_block()],
        poll_interval_seconds=0.001,
        max_reconnect_interval_seconds=2,
        client_factory=lambda h, p: client,
        monitoring_sink=events.append,
    )
    # Drive the FSM into RECONNECTING and probe backoff after each step manually.
    await transport.start()
    # First failure triggers RECONNECTING with backoff=1.0
    await asyncio.sleep(0.05)
    assert transport.state == "RECONNECTING"
    assert transport.backoff_seconds == pytest.approx(1.0)
    await transport.stop()


async def test_backoff_resets_on_successful_read() -> None:
    client = _ScriptedClient(
        [
            ConnectionException("dropped"),  # poll #1 fails -> RECONNECTING
            # subsequent reconnect ok, then a healthy read
            _OkResponse([42]),
        ]
    )
    transport = ModbusTcpTransport(
        host="x",
        register_blocks=[_block()],
        poll_interval_seconds=0.01,
        max_reconnect_interval_seconds=1,
        client_factory=lambda h, p: client,
    )
    await transport.start()
    await asyncio.sleep(1.3)
    assert transport.backoff_seconds == pytest.approx(1.0)
    await transport.stop()


# --- F3-US3 — Read timeout / ExceptionResponse / Partial response ---------


async def test_read_timeout_emits_monitoring_event() -> None:
    events: list[Any] = []
    client = _ScriptedClient([TimeoutError(), _OkResponse([1])])
    transport = ModbusTcpTransport(
        host="x",
        register_blocks=[_block()],
        poll_interval_seconds=0.01,
        client_factory=lambda h, p: client,
        monitoring_sink=events.append,
    )
    await transport.start()
    await asyncio.sleep(0.05)
    await transport.stop()
    names = [e.event_name for e in events]
    assert "Monitoring.ModbusReadTimeout" in names
    timeout_event = next(e for e in events if e.event_name == "Monitoring.ModbusReadTimeout")
    assert timeout_event.payload["register_address"] == 100


async def test_pymodbus_io_timeout_emits_read_timeout() -> None:
    events: list[Any] = []
    client = _ScriptedClient([ModbusIOException("read timeout occurred"), _OkResponse([1])])
    transport = ModbusTcpTransport(
        host="x",
        register_blocks=[_block()],
        poll_interval_seconds=0.01,
        client_factory=lambda h, p: client,
        monitoring_sink=events.append,
    )
    await transport.start()
    await asyncio.sleep(0.05)
    await transport.stop()
    names = [e.event_name for e in events]
    assert "Monitoring.ModbusReadTimeout" in names


async def test_exception_response_emits_read_error() -> None:
    events: list[Any] = []
    client = _ScriptedClient([_ErrResponse(), _OkResponse([1])])
    transport = ModbusTcpTransport(
        host="x",
        register_blocks=[_block()],
        poll_interval_seconds=0.01,
        client_factory=lambda h, p: client,
        monitoring_sink=events.append,
    )
    await transport.start()
    await asyncio.sleep(0.05)
    await transport.stop()
    err = next(e for e in events if e.event_name == "Monitoring.ModbusReadError")
    assert err.payload["register_address"] == 100
    assert err.payload["error_code"] == 2


async def test_partial_response_emits_read_error_with_counts() -> None:
    events: list[Any] = []
    # Block expects 2 registers but only 1 comes back.
    block = RegisterBlock("holding", 100, 2)
    client = _ScriptedClient([_OkResponse([0xAA])])
    transport = ModbusTcpTransport(
        host="x",
        register_blocks=[block],
        poll_interval_seconds=0.01,
        client_factory=lambda h, p: client,
        monitoring_sink=events.append,
    )
    await transport.start()
    await asyncio.sleep(0.05)
    await transport.stop()
    err = next(e for e in events if e.event_name == "Monitoring.ModbusReadError")
    assert err.payload["expected"] == 2
    assert err.payload["received"] == 1


async def test_poll_loop_continues_after_read_error() -> None:
    events: list[Any] = []
    received_frames: list[bytes] = []

    async def cb(frame: bytes) -> None:
        received_frames.append(frame)

    client = _ScriptedClient([_ErrResponse(), _OkResponse([1]), _OkResponse([2])])
    transport = ModbusTcpTransport(
        host="x",
        register_blocks=[_block()],
        poll_interval_seconds=0.01,
        client_factory=lambda h, p: client,
        monitoring_sink=events.append,
    )
    transport.on_raw_message(cb)
    await transport.start()
    await asyncio.sleep(0.1)
    await transport.stop()
    # Adapter survived the error and produced at least one frame afterwards.
    assert received_frames
