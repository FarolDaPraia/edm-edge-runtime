"""Modbus TCP simulator pytest fixture (EE-06-F5-US1).

Provides an in-process pymodbus TCP server bound to a non-privileged port so
integration tests can exercise the full Modbus adapter stack without real
hardware.

Usage:
    from adapter.tests.fixtures.modbus_simulator import modbus_simulator  # noqa

    async def test_happy_path(modbus_simulator):
        holding = [0] * 200
        holding[100] = 0x4170
        holding[101] = 0x0000
        port = await modbus_simulator.start(holding=holding)
        ...

Note: pymodbus 3.13 caches register values inside the data block at
construction time, so initial values must be supplied via ``start()`` rather
than mutated after the fact.
"""

from __future__ import annotations

import asyncio
import socket
from collections.abc import AsyncIterator

import pytest_asyncio
from pymodbus.datastore import (
    ModbusDeviceContext,
    ModbusSequentialDataBlock,
    ModbusServerContext,
)
from pymodbus.server import ModbusTcpServer


def _free_port(preferred: int = 5020) -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("localhost", preferred))
        return preferred
    except OSError:
        sock.close()
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("localhost", 0))
        port = sock.getsockname()[1]
        return port
    finally:
        sock.close()


class SimulatorFactory:
    """Lazily starts pymodbus TCP servers and tracks them for cleanup."""

    def __init__(self) -> None:
        self._handles: list[tuple[ModbusTcpServer, asyncio.Task[None]]] = []

    async def start(
        self,
        *,
        holding: list[int] | None = None,
        input_registers: list[int] | None = None,
        size: int = 1024,
    ) -> int:
        """Start a server pre-populated with the given register values.

        Returns the port the server bound to (``5020`` when free).
        """
        holding_values = list(holding) if holding is not None else [0] * size
        input_values = list(input_registers) if input_registers is not None else [0] * size
        # Pad to ``size`` so callers don't have to enumerate every address.
        if len(holding_values) < size:
            holding_values += [0] * (size - len(holding_values))
        if len(input_values) < size:
            input_values += [0] * (size - len(input_values))

        port = _free_port()
        # pymodbus 3.13 deprecated-path quirk: separate hr/ir blocks return
        # zero-padded reads. Until SimData/SimDevice migration we share a
        # single block between holding and input registers; tests that need
        # different data per register-type should parametrize the fixture.
        merged = [h | i for h, i in zip(holding_values, input_values, strict=False)]
        block = ModbusSequentialDataBlock(1, merged)
        slave = ModbusDeviceContext(hr=block, ir=block)
        context = ModbusServerContext(devices=slave, single=True)
        server = ModbusTcpServer(context=context, address=("localhost", port))
        server_task = asyncio.create_task(server.serve_forever())

        for _ in range(100):
            if server.is_active():
                await asyncio.sleep(0.1)
                break
            await asyncio.sleep(0.02)

        self._handles.append((server, server_task))
        return port

    async def shutdown(self) -> None:
        for server, task in self._handles:
            try:
                await server.shutdown()
            except Exception:
                pass
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        self._handles.clear()


@pytest_asyncio.fixture
async def modbus_simulator() -> AsyncIterator[SimulatorFactory]:
    """Function-scoped factory; tests call ``start(...)`` with their data."""
    factory = SimulatorFactory()
    try:
        yield factory
    finally:
        await factory.shutdown()
