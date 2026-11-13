"""SUN2000 Modbus TCP simulator CLI wrapper (EE-10-F1).

Thin wrapper around ``adapter.tests.fixtures.sun2000_simulator``. Run from the
repo root::

    python -m tools.sim.sun2000_sim --status running --peak-power 15.0
    python -m tools.sim.sun2000_sim --status fault --fault-code 2
    python -m tools.sim.sun2000_sim --status shutdown

Default port is 5020 (non-privileged); pass ``--port 502`` explicitly for the
real-hardware port.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

# Make the in-tree adapter package importable when running from the repo.
_REPO_ROOT = Path(__file__).resolve().parents[2]
_ADAPTER_TESTS = _REPO_ROOT / "packages" / "adapter" / "tests"
if str(_ADAPTER_TESTS) not in sys.path:
    sys.path.insert(0, str(_ADAPTER_TESTS))

from fixtures.sun2000_simulator import (  # noqa: E402
    DEFAULT_INITIAL_TOTAL_KWH,
    DEFAULT_PEAK_KW,
    DEFAULT_PORT,
    DEFAULT_UPDATE_INTERVAL,
    Sun2000Simulator,
    solar_curve,
)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="SUN2000 Modbus TCP simulator (EE-10-F1)")
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"Modbus TCP port (default: {DEFAULT_PORT}; falls back to free port)",
    )
    parser.add_argument(
        "--status",
        choices=["running", "fault", "shutdown", "standby"],
        default="running",
    )
    parser.add_argument("--fault-code", type=int, default=2)
    parser.add_argument(
        "--peak-power",
        type=float,
        default=DEFAULT_PEAK_KW,
        help=f"Peak active power in kW (default: {DEFAULT_PEAK_KW})",
    )
    parser.add_argument(
        "--initial-total-kwh",
        type=float,
        default=DEFAULT_INITIAL_TOTAL_KWH,
        help=f"Initial total energy in kWh (default: {DEFAULT_INITIAL_TOTAL_KWH})",
    )
    parser.add_argument(
        "--update-interval",
        type=float,
        default=DEFAULT_UPDATE_INTERVAL,
        help=f"Register-update interval in seconds (default: {DEFAULT_UPDATE_INTERVAL})",
    )
    return parser.parse_args()


async def _run(args: argparse.Namespace) -> None:
    sim = Sun2000Simulator(
        port=args.port,
        status=args.status,
        fault_code=args.fault_code,
        peak_kw=args.peak_power,
        initial_total_kwh=args.initial_total_kwh,
        update_interval=args.update_interval,
    )
    actual_port = await sim.start()
    print(f"[SUN2000-SIM] Bereit. Modbus-TCP auf Port {actual_port}.")
    print(
        f"[SUN2000-SIM] Status: {args.status} | Fault: {args.fault_code} | "
        f"Peak: {args.peak_power} kW | Total: {args.initial_total_kwh} kWh"
    )
    try:
        while True:
            await asyncio.sleep(args.update_interval)
            kw = solar_curve(_now_hour(), args.peak_power) if args.status == "running" else 0.0
            print(
                f"[SUN2000-SIM] Power: {kw:.2f} kW | "
                f"Daily: {sim.daily_kwh:.2f} kWh | Total: {sim.total_kwh:.1f} kWh"
            )
    finally:
        await sim.shutdown()


def _now_hour() -> float:
    from datetime import UTC, datetime

    n = datetime.now(tz=UTC)
    return n.hour + n.minute / 60.0


def main() -> None:
    try:
        asyncio.run(_run(_parse_args()))
    except KeyboardInterrupt:
        print("\n[SUN2000-SIM] Beendet.")
        sys.exit(0)


if __name__ == "__main__":
    main()
