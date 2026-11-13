"""Modbus TCP Transport (EE-06-F1 + EE-06-F3).

Refs:
- EE-02-F1 base.py — TransportSource(start/stop/on_raw_message)
- EE-06-F1-US1 ModbusTcpTransport class
- EE-06-F1-US2 Poll-Loop + bytes-frame serialization + block grouping
- EE-06-F1-US3 client_factory hook for tests
- EE-06-F3-US1 4-state FSM (INITIAL/CONNECTED/RECONNECTING/STOPPED)
- EE-06-F3-US2 Exponential backoff min(prev*2, cap)
- EE-06-F3-US3 ReadTimeout / ExceptionResponse / Partial Response monitoring

Wire format between Transport and FormatSource (per F1-US2 AC4):
    [2B: address uint16BE][2B: count uint16BE][n*2B: register values uint16BE]
"""

from __future__ import annotations

import asyncio
import struct
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from adapter.ingest.transport.base import TransportSource

RegisterType = Literal["holding", "input"]
TransportState = Literal["INITIAL", "CONNECTED", "RECONNECTING", "STOPPED"]
MonitoringSink = Callable[[Any], None]

_DATA_TYPE_WIDTH: dict[str, int] = {
    "INT16": 1,
    "UINT16": 1,
    "INT32": 2,
    "UINT32": 2,
    "FLOAT32": 2,
}

_INITIAL_BACKOFF = 1.0


@dataclass(frozen=True)
class RegisterBlock:
    """Contiguous range of Modbus registers to read in one request."""

    register_type: RegisterType
    address: int
    count: int


def _build_default_client_factory(timeout: float) -> Callable[[str, int], Any]:
    def _factory(host: str, port: int) -> Any:
        from pymodbus.client import AsyncModbusTcpClient

        return AsyncModbusTcpClient(host, port=port, timeout=timeout)

    return _factory


class ModbusTcpTransport(TransportSource):
    """Modbus TCP TransportSource with FSM and reconnect (EE-06-F1 + F3)."""

    def __init__(
        self,
        host: str,
        port: int = 502,
        unit_id: int = 1,
        poll_interval_seconds: float = 5.0,
        read_timeout_seconds: float = 3.0,
        max_reconnect_interval_seconds: int = 60,
        register_blocks: list[RegisterBlock] | None = None,
        client_factory: Callable[[str, int], Any] | None = None,
        monitoring_sink: MonitoringSink | None = None,
        register_base: int = 0,
    ) -> None:
        self._host = host
        self._port = port
        self._unit_id = unit_id
        self._poll_interval = poll_interval_seconds
        self._read_timeout = read_timeout_seconds
        self._max_reconnect_interval = float(max_reconnect_interval_seconds)
        self._register_blocks: list[RegisterBlock] = list(register_blocks or [])
        # EE-10-F2-US1: absolute address - register_base = wire address.
        self._register_base = register_base
        self._client_factory: Callable[[str, int], Any] = (
            client_factory
            if client_factory is not None
            else _build_default_client_factory(read_timeout_seconds)
        )
        self._monitoring_sink = monitoring_sink
        self._client: Any = None
        self._poll_task: asyncio.Task[None] | None = None
        self._callback: Callable[[bytes], Awaitable[None]] | None = None
        self._stopping = False
        self._state: TransportState = "INITIAL"
        self._backoff = _INITIAL_BACKOFF

    @property
    def state(self) -> TransportState:
        return self._state

    @property
    def backoff_seconds(self) -> float:
        return self._backoff

    def on_raw_message(self, callback: Callable[[bytes], Awaitable[None]]) -> None:
        self._callback = callback

    async def start(self) -> None:
        if self._state == "STOPPED":
            raise RuntimeError("transport already stopped — instantiate a new one")
        self._stopping = False
        self._client = self._client_factory(self._host, self._port)
        try:
            await _maybe_await(getattr(self._client, "connect", _noop)())
            self._state = "CONNECTED"
            self._backoff = _INITIAL_BACKOFF
        except Exception as exc:  # transient — start reconnect loop instead of failing
            self._enter_reconnecting(reason=repr(exc))
        self._poll_task = asyncio.create_task(self._poll_loop())

    async def stop(self) -> None:
        self._stopping = True
        previous_state = self._state
        self._state = "STOPPED"
        if self._poll_task is not None:
            self._poll_task.cancel()
            try:
                await self._poll_task
            except (asyncio.CancelledError, Exception):
                pass
            self._poll_task = None
        if self._client is not None:
            try:
                await _maybe_await(getattr(self._client, "close", _noop)())
            except Exception:
                pass
            self._client = None
        # No monitoring event for clean stop; previous_state retained for callers/tests.
        _ = previous_state

    async def _poll_loop(self) -> None:
        try:
            while not self._stopping:
                if self._state == "RECONNECTING":
                    await self._reconnect_step()
                    continue
                if self._state != "CONNECTED":
                    await asyncio.sleep(self._poll_interval)
                    continue
                for block in self._register_blocks:
                    if self._stopping or self._state != "CONNECTED":
                        break
                    await self._read_one(block)
                await asyncio.sleep(self._poll_interval)
        except asyncio.CancelledError:
            raise

    async def _read_one(self, block: RegisterBlock) -> None:
        from pymodbus.exceptions import ConnectionException, ModbusException

        if self._client is None:
            return
        read_fn = (
            self._client.read_holding_registers
            if block.register_type == "holding"
            else self._client.read_input_registers
        )
        wire_address = block.address - self._register_base
        try:
            try:
                # pymodbus >= 3.8: device_id; older: slave
                response = await read_fn(wire_address, count=block.count, device_id=self._unit_id)
            except TypeError:
                response = await read_fn(wire_address, count=block.count, slave=self._unit_id)
        except TimeoutError:
            self._emit(
                "Monitoring.ModbusReadTimeout",
                {
                    "register_address": block.address,
                    "elapsed_ms": int(self._read_timeout * 1000),
                },
            )
            return
        except ConnectionException as exc:
            self._enter_reconnecting(reason=repr(exc))
            return
        except (ModbusException, OSError) as exc:
            # pymodbus uses ModbusIOException for timeouts; treat as connection-level.
            if "timeout" in str(exc).lower() or "no response" in str(exc).lower():
                self._emit(
                    "Monitoring.ModbusReadTimeout",
                    {
                        "register_address": block.address,
                        "elapsed_ms": int(self._read_timeout * 1000),
                    },
                )
                return
            self._enter_reconnecting(reason=repr(exc))
            return

        if hasattr(response, "isError") and response.isError():
            self._emit(
                "Monitoring.ModbusReadError",
                {
                    "register_address": block.address,
                    "error_code": getattr(response, "exception_code", None),
                },
            )
            return

        registers = list(getattr(response, "registers", []) or [])
        if len(registers) != block.count:
            self._emit(
                "Monitoring.ModbusReadError",
                {
                    "register_address": block.address,
                    "expected": block.count,
                    "received": len(registers),
                },
            )
            return

        # Successful read — reset backoff and emit frame.
        self._backoff = _INITIAL_BACKOFF
        if self._callback is not None:
            await self._callback(serialize_frame(block.address, block.count, registers))

    def _enter_reconnecting(self, *, reason: str) -> None:
        if self._state in ("RECONNECTING", "STOPPED"):
            return
        self._state = "RECONNECTING"
        self._emit(
            "Monitoring.ModbusConnectionLost",
            {"host": self._host, "port": self._port, "reason": reason},
        )

    async def _reconnect_step(self) -> None:
        await asyncio.sleep(self._backoff)
        if self._stopping or self._state == "STOPPED":
            return
        success = False
        try:
            await _maybe_await(getattr(self._client, "connect", _noop)())
            connected_attr = getattr(self._client, "connected", None)
            success = bool(connected_attr) if connected_attr is not None else True
        except Exception:
            success = False
        if success:
            self._state = "CONNECTED"
            self._backoff = _INITIAL_BACKOFF
            self._emit(
                "Monitoring.ModbusReconnected",
                {"host": self._host, "port": self._port},
            )
        else:
            self._backoff = min(self._backoff * 2, self._max_reconnect_interval)

    def _emit(self, event_name: str, payload: dict[str, Any]) -> None:
        if self._monitoring_sink is None:
            return
        from core.models.events import MonitoringEvent

        self._monitoring_sink(
            MonitoringEvent(
                event_name=event_name,
                detected_at=datetime.now(tz=UTC),
                payload=payload,
            )
        )


def serialize_frame(address: int, count: int, registers: list[int]) -> bytes:
    """Serialize a Modbus response into the EE-06 wire-format frame.

    Layout: [2B address uint16BE][2B count uint16BE][n*2B values uint16BE]
    """
    if len(registers) != count:
        count = len(registers)
    return struct.pack(f">HH{count}H", address, count, *registers)


def parse_frame_header(frame: bytes) -> tuple[int, int]:
    """Return (address, count) from a wire-format frame."""
    if len(frame) < 4:
        raise ValueError("frame too short for header")
    address, count = struct.unpack_from(">HH", frame, 0)
    return address, count


def group_signals_into_blocks(
    signals: list[dict[str, Any]],
    *,
    max_gap: int = 5,
) -> list[RegisterBlock]:
    """Group signal addresses into contiguous read blocks (F1-US2 AC3).

    Algorithm:
    1. Sort by (register_type, address).
    2. Within the same register_type, merge two adjacent entries when
       ``next_address - end_of_previous <= max_gap`` (default 5).
    3. Each entry's width comes from its data_type
       (INT16/UINT16=1 register, INT32/UINT32/FLOAT32=2 registers).

    The Modbus 125-register-per-read limit is not enforced here (demo
    setup has fewer than ~30 registers); a follow-up may add ``max_block_size``
    capping.
    """
    items: list[tuple[str, int, int]] = []
    for signal in signals:
        rtype = signal["register_type"]
        addr = int(signal["address"])
        dtype = signal["data_type"]
        if dtype not in _DATA_TYPE_WIDTH:
            raise ValueError(f"unsupported data_type: {dtype!r}")
        items.append((rtype, addr, _DATA_TYPE_WIDTH[dtype]))
    items.sort(key=lambda item: (item[0], item[1]))

    blocks: list[RegisterBlock] = []
    current_type: str | None = None
    current_start = 0
    current_end = 0
    for rtype, addr, width in items:
        end = addr + width
        if current_type == rtype and addr - current_end <= max_gap:
            current_end = max(current_end, end)
        else:
            if current_type is not None:
                blocks.append(
                    RegisterBlock(
                        register_type=current_type,  # type: ignore[arg-type]
                        address=current_start,
                        count=current_end - current_start,
                    )
                )
            current_type = rtype
            current_start = addr
            current_end = end
    if current_type is not None:
        blocks.append(
            RegisterBlock(
                register_type=current_type,  # type: ignore[arg-type]
                address=current_start,
                count=current_end - current_start,
            )
        )
    return blocks


def _noop() -> None:
    return None


async def _maybe_await(value: Any) -> Any:
    if asyncio.iscoroutine(value):
        return await value
    return value
