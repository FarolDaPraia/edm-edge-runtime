"""SUN2000 Modbus TCP simulator (EE-10-F1).

Simulates a Huawei SUN2000 inverter over Modbus TCP for the pv_monitoring use
case. Runs as a pytest fixture (``Sun2000SimulatorFactory``) and as a CLI tool
via ``tools/sim/sun2000_sim.py``.

Register layout (SUN2000MA Issue 08, interleaved MPPT):

    32000          Device Status        UINT16
    32008          Fault Code           UINT16
    32016/18/20/22 MPPT 1-4 Voltage     UINT16  0.1 V
    32017/19/21/23 MPPT 1-4 Current     UINT16  0.01 A
    32064-32065    Active Power Total   INT32   1 W
    32106-32107    Daily Energy Yield   UINT32  0.01 kWh
    32114-32115    Total Energy Yield   UINT32  0.1 kWh

pymodbus 3.13 stores ``start_address`` as INT16 internally, so the data block
starts at index 1; the adapter must offset absolute addresses by ``REG_BASE``
before sending (see EE-10-F2-US1).
"""

from __future__ import annotations

import asyncio
import math
import socket
import struct
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest_asyncio
from pymodbus.datastore import (
    ModbusDeviceContext,
    ModbusSequentialDataBlock,
    ModbusServerContext,
)
from pymodbus.server import ModbusTcpServer

# --- Register addresses (SUN2000MA Issue 08) -------------------------------

REG_DEVICE_STATUS = 32000
REG_FAULT_CODE = 32008
REG_MPPT1_VOLTAGE = 32016
REG_MPPT1_CURRENT = 32017
REG_MPPT2_VOLTAGE = 32018
REG_MPPT2_CURRENT = 32019
REG_MPPT3_VOLTAGE = 32020
REG_MPPT3_CURRENT = 32021
REG_MPPT4_VOLTAGE = 32022
REG_MPPT4_CURRENT = 32023
REG_ACTIVE_POWER = 32064
REG_DAILY_ENERGY = 32106
REG_TOTAL_ENERGY = 32114

# Device Status codes (SUN2000MA Issue 08, Table 3-2)
STATUS_CODES: dict[str, int] = {
    "running": 0x0200,
    "fault": 0x0808,
    "shutdown": 0x0002,
    "standby": 0x0004,
}

# Block layout: pymodbus stores start_address as INT16, so 32000 would overflow.
# Block starts at index 1 and the adapter must offset (see F2-US1).
REG_BASE = 32000
REG_BLOCK_START = 1
REG_COUNT = 120

DEFAULT_PORT = 5020
DEFAULT_PEAK_KW = 15.0
DEFAULT_INITIAL_TOTAL_KWH = 12450.7
DEFAULT_UPDATE_INTERVAL = 5.0


# --- Register helpers ------------------------------------------------------


def _idx(address: int) -> int:
    return address - REG_BASE


def _to_signed16(value: int) -> int:
    """pymodbus 3.13 stores registers as signed INT16; values > 32767 wrap."""
    value &= 0xFFFF
    return value - 65536 if value > 32767 else value


def _set_uint16(regs: list[int], address: int, value: int) -> None:
    regs[_idx(address)] = _to_signed16(value & 0xFFFF)


def _set_int32(regs: list[int], address: int, value: int) -> None:
    high, low = struct.unpack(">HH", struct.pack(">i", value))
    regs[_idx(address)] = _to_signed16(high)
    regs[_idx(address) + 1] = _to_signed16(low)


def _set_uint32(regs: list[int], address: int, value: int) -> None:
    high, low = struct.unpack(">HH", struct.pack(">I", value))
    regs[_idx(address)] = _to_signed16(high)
    regs[_idx(address) + 1] = _to_signed16(low)


# --- Solar curve (deterministic, exposed for unit tests) -------------------

SUNRISE_HOUR = 6.0
SUNSET_HOUR = 20.0


def solar_curve(hour: float, peak_kw: float) -> float:
    """Active power in kW for a given clock hour (0.0–24.0).

    0 kW outside [SUNRISE_HOUR, SUNSET_HOUR]; sine arc between them.
    """
    if hour < SUNRISE_HOUR or hour > SUNSET_HOUR:
        return 0.0
    angle = math.pi * (hour - SUNRISE_HOUR) / (SUNSET_HOUR - SUNRISE_HOUR)
    return peak_kw * math.sin(angle)


def _build_registers(
    *,
    status: str,
    fault_code: int,
    peak_kw: float,
    daily_kwh: float,
    total_kwh: float,
    hour: float,
) -> list[int]:
    regs = [0] * REG_COUNT
    _set_uint16(regs, REG_DEVICE_STATUS, STATUS_CODES.get(status, STATUS_CODES["running"]))
    _set_uint16(regs, REG_FAULT_CODE, fault_code if status == "fault" else 0)

    active_power_w = int(solar_curve(hour, peak_kw) * 1000) if status == "running" else 0
    _set_int32(regs, REG_ACTIVE_POWER, active_power_w)

    power_ratio = active_power_w / (peak_kw * 1000) if peak_kw > 0 else 0.0
    mppt_pairs = (
        (REG_MPPT1_VOLTAGE, REG_MPPT1_CURRENT),
        (REG_MPPT2_VOLTAGE, REG_MPPT2_CURRENT),
        (REG_MPPT3_VOLTAGE, REG_MPPT3_CURRENT),
        (REG_MPPT4_VOLTAGE, REG_MPPT4_CURRENT),
    )
    for i, (v_reg, c_reg) in enumerate(mppt_pairs):
        variation = 1.0 + (i - 1.5) * 0.02
        _set_uint16(regs, v_reg, int(3800 * variation))
        _set_uint16(regs, c_reg, int(power_ratio * 800 * variation))

    _set_uint32(regs, REG_DAILY_ENERGY, int(daily_kwh * 100))
    _set_uint32(regs, REG_TOTAL_ENERGY, int(total_kwh * 10))
    return regs


def _free_port(preferred: int) -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("localhost", preferred))
        return preferred
    except OSError:
        sock.close()
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("localhost", 0))
        return sock.getsockname()[1]
    finally:
        sock.close()


# --- Simulator runtime -----------------------------------------------------


class Sun2000Simulator:
    """One running SUN2000 simulator instance."""

    def __init__(
        self,
        *,
        port: int,
        status: str,
        fault_code: int,
        peak_kw: float,
        initial_total_kwh: float,
        update_interval: float,
        hour_provider=None,
    ) -> None:
        self.port = port
        self._status = status
        self._fault_code = fault_code
        self._peak_kw = peak_kw
        self._daily_kwh = 0.0
        self._total_kwh = initial_total_kwh
        self._update_interval = update_interval
        self._hour_provider = hour_provider or _wallclock_hour
        self._server: ModbusTcpServer | None = None
        self._server_task: asyncio.Task[None] | None = None
        self._update_task: asyncio.Task[None] | None = None
        self._block: ModbusSequentialDataBlock | None = None

    async def start(self) -> int:
        regs = _build_registers(
            status=self._status,
            fault_code=self._fault_code,
            peak_kw=self._peak_kw,
            daily_kwh=self._daily_kwh,
            total_kwh=self._total_kwh,
            hour=self._hour_provider(),
        )
        self._block = ModbusSequentialDataBlock(REG_BLOCK_START, regs)
        slave = ModbusDeviceContext(hr=self._block, ir=self._block)
        context = ModbusServerContext(devices=slave, single=True)
        self.port = _free_port(self.port)
        self._server = ModbusTcpServer(context=context, address=("localhost", self.port))
        self._server_task = asyncio.create_task(self._server.serve_forever())

        for _ in range(100):
            if self._server.is_active():
                break
            await asyncio.sleep(0.02)

        self._update_task = asyncio.create_task(self._update_loop())
        return self.port

    async def shutdown(self) -> None:
        for task in (self._update_task, self._server_task):
            if task is not None:
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass
        if self._server is not None:
            try:
                await self._server.shutdown()
            except Exception:
                pass

    async def _update_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(self._update_interval)
                hour = self._hour_provider()
                current_kw = solar_curve(hour, self._peak_kw) if self._status == "running" else 0.0
                delta = current_kw * (self._update_interval / 3600.0)
                self._daily_kwh += delta
                self._total_kwh += delta
                self._refresh_block(hour)
        except asyncio.CancelledError:
            raise

    def _refresh_block(self, hour: float) -> None:
        if self._block is None:
            return
        new_regs = _build_registers(
            status=self._status,
            fault_code=self._fault_code,
            peak_kw=self._peak_kw,
            daily_kwh=self._daily_kwh,
            total_kwh=self._total_kwh,
            hour=hour,
        )
        # pymodbus 3.13: simdata[0].values is the live register list. Tech-debt
        # tracked under EE-06-F5 SimData/SimDevice migration.
        values = self._block.simdata[0].values
        for idx, val in enumerate(new_regs):
            if idx < len(values):
                values[idx] = val

    @property
    def daily_kwh(self) -> float:
        return self._daily_kwh

    @property
    def total_kwh(self) -> float:
        return self._total_kwh


def _wallclock_hour() -> float:
    now = datetime.now(tz=UTC)
    return now.hour + now.minute / 60.0


# --- Fixture factory -------------------------------------------------------


class Sun2000SimulatorFactory:
    """Pytest fixture: lazy-starts SUN2000 simulators and tears them down."""

    def __init__(self) -> None:
        self._sims: list[Sun2000Simulator] = []

    async def start(
        self,
        *,
        port: int = DEFAULT_PORT,
        status: str = "running",
        fault_code: int = 0,
        peak_kw: float = DEFAULT_PEAK_KW,
        initial_total_kwh: float = DEFAULT_INITIAL_TOTAL_KWH,
        update_interval: float = DEFAULT_UPDATE_INTERVAL,
        hour_provider=None,
    ) -> Sun2000Simulator:
        sim = Sun2000Simulator(
            port=port,
            status=status,
            fault_code=fault_code,
            peak_kw=peak_kw,
            initial_total_kwh=initial_total_kwh,
            update_interval=update_interval,
            hour_provider=hour_provider,
        )
        await sim.start()
        self._sims.append(sim)
        return sim

    async def shutdown(self) -> None:
        for sim in self._sims:
            await sim.shutdown()
        self._sims.clear()


@pytest_asyncio.fixture
async def sun2000_simulator() -> AsyncIterator[Sun2000SimulatorFactory]:
    """Function-scoped factory; tests call ``start(...)`` with their config."""
    factory = Sun2000SimulatorFactory()
    try:
        yield factory
    finally:
        await factory.shutdown()
