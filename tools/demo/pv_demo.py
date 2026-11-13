"""EE-10 PV monitoring local demo — kein Backend, alles als print().

Run from the repo root (zwei Terminals)::

    # Terminal A — Simulator
    python -m tools.sim.sun2000_sim --status running --peak-power 15.0

    # Terminal B — Demo (SUN2000-Adapter -> BehaviorEngine -> EventBus
    #                   -> PvMonitoringApp -> PrintSubmitter)
    python -m tools.demo.pv_demo

Wechsele in Terminal A auf ``--status fault --fault-code 2``, um einen
FLANK-Übergang (DeviceStatusChanged + FaultDetected) zu erzeugen — der
``pv_domain_events``-Stream erscheint innerhalb 1 s in Terminal B.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from adapter.behavior.engine import BehaviorEngine
from adapter.behavior.event_builder import EventBuilder
from adapter.config import MappingEntry, parse_modbus_signals
from adapter.ingest.factory import build_ingest
from adapter.normalize.pv_mapper import PvDomainEventMapper
from adapter.normalize.signal_registry import SignalRegistry, SignalValue
from core.events import EDMEvent, MiniApp
from event_bus import EventBus
from pv_monitoring import PvMonitoringApp

SUN2000_YAML = (
    Path(__file__).resolve().parents[2] / "packages" / "adapter" / "adapters" / "sun2000.yaml"
)


class PrintSubmitter:
    """ReportSubmitter-Stub: schreibt jeden Submit nach stdout."""

    async def submit(self, application_name: str, events: Sequence[EDMEvent]) -> None:
        ts = datetime.now(tz=UTC).strftime("%H:%M:%S")
        if not events:
            print(f"[{ts}] [{application_name}] (empty flush)", flush=True)
            return
        print(f"[{ts}] [{application_name}] {len(events)} event(s):", flush=True)
        for ev in events:
            print(f"           - {ev.event_name}: {ev.model_dump_json()}", flush=True)


class _StaticSubscribers:
    def __init__(self, apps: list[MiniApp]) -> None:
        self._apps = apps

    def get_subscribers(self, event_name: str) -> list[MiniApp]:
        return [a for a in self._apps if any(s.event_name == event_name for s in a.subscriptions)]


def _load_cfg() -> dict[str, Any]:
    with SUN2000_YAML.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


async def run(report_interval_seconds: float) -> int:
    cfg = _load_cfg()
    adapter_id: str = cfg["adapter"]["id"]
    signals = parse_modbus_signals(cfg["signals"])
    mapping_entries = [MappingEntry(**m) for m in cfg["mapping"]]

    registry = SignalRegistry()

    submitter = PrintSubmitter()
    pv_app = PvMonitoringApp(submitter=submitter, report_interval_seconds=report_interval_seconds)
    bus = EventBus(_StaticSubscribers([pv_app]))

    builder = EventBuilder(adapter_id=adapter_id, signals=signals)
    engine = BehaviorEngine(
        mapping_entries,
        registry,
        builder,
        bus,
        domain_event_mapper=PvDomainEventMapper(),
    )

    transport, fmt = build_ingest(cfg)

    async def _ingest(frame: bytes) -> None:
        for sample in fmt.parse(frame):
            sid = sample.source_id
            if sid is None:
                continue
            registry.update(sid, SignalValue(float(sample.raw_value), datetime.now(tz=UTC)))
            engine.on_signal_update(sid)

    transport.on_raw_message(_ingest)

    await bus.start()
    await engine.start()
    await pv_app.start()
    await transport.start()

    t_cfg = cfg["hardware"]["transport"]
    print(
        f"[pv_demo] Modbus TCP -> {t_cfg['host']}:{t_cfg['port']}  "
        f"poll={t_cfg['poll_interval_seconds']}s  "
        f"report-flush={report_interval_seconds}s",
        flush=True,
    )
    print("[pv_demo] CTRL+C zum Beenden.", flush=True)

    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        await transport.stop()
        await pv_app.stop()
        await engine.stop()
        await bus.stop()
    return 0


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="EE-10 PV monitoring local demo")
    p.add_argument(
        "--report-interval",
        type=float,
        default=10.0,
        help=(
            "pv_measurement Flush-Intervall in s (default 10; Produktion: 900). "
            "pv_domain_events submitted weiterhin inline."
        ),
    )
    return p.parse_args()


def main() -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        for stream in (sys.stdout, sys.stderr):
            reconf = getattr(stream, "reconfigure", None)
            if reconf is not None:
                reconf(encoding="utf-8")

    logging.basicConfig(
        level=logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    args = _parse_args()
    try:
        rc = asyncio.run(run(args.report_interval))
    except KeyboardInterrupt:
        print("\n[pv_demo] Beendet.", flush=True)
        rc = 0
    raise SystemExit(rc)


if __name__ == "__main__":
    main()
