"""End-to-end Walking Skeleton smoke test against the real bitShake MT631.

Wires the integrated EE-07 pipeline:

    MqttTransport (F4)
       -> IngressBuffer (F5)
       -> JsonFormat + JSONPath extraction (F1 vendor_signal)
       -> SignalRegistry (F7-US2: SignalValue carries received_at)
       -> BehaviorEngine.on_signal_update (F7-US1)
       -> EventBuilder.build (F7-US2)
       -> EventBus.publish (F2-US1)
       -> ConsoleSink.on_event  (MiniApp Protocol — F2-US2)

This is the F10 precursor — runs without F3 (App Registry Lifecycle), F8
(apps_edge wiring) or F9 (Console Mini-App), instead inlining a minimal
console-printing MiniApp.

Usage:
    uv run python scripts/test_walking_skeleton.py
    uv run python scripts/test_walking_skeleton.py --duration 60

Requirements:
    - Local MQTT broker reachable
    - bitShake MT631 connected and publishing on `tele/smr/#`
    - hw_adapters/bitShake/config.yaml as the adapter spec

Not run in CI.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from adapter.behavior.engine import BehaviorEngine
from adapter.behavior.event_builder import EventBuilder
from adapter.buffer.ingress import IngressBuffer
from adapter.config import MappingEntry, MappingSample, SignalEntry
from adapter.ingest.transport.mqtt import MqttTransport
from adapter.normalize.mapping_engine import MappingEngine
from adapter.normalize.signal_registry import SignalRegistry, SignalValue
from core.events import EDMEvent, EventSubscription
from core.signals.enums import AggregationStrategy, BehaviorType
from event_bus import EventBus, EventSubscriberRegistry

DEFAULT_CONFIG = Path("hw_adapters/bitShake/config.yaml")
DEFAULT_DURATION_S = 60.0


# --- Console sink (minimal MiniApp Protocol implementation) -------------------


@dataclass
class ConsoleSink:
    name: str
    subscriptions: list[EventSubscription]
    counts: Counter[str] = field(default_factory=Counter)

    async def on_event(self, event: EDMEvent) -> None:
        self.counts[event.event_name] += 1
        sample_summary = ", ".join(
            f"{s.phase or '_'}={s.value:g}{s.unit or ''}" for s in event.samples
        )
        static = f"  static={event.static_fields}" if event.static_fields else ""
        print(
            f"[{event.received_at.isoformat(timespec='milliseconds')}] "
            f"{event.event_name:<32}  {sample_summary}{static}"
        )


# --- Tiny JSONPath resolver (bitShake uses plain `$.A.B.C` only) --------------


def _resolve_jsonpath(payload: Any, path: str) -> float | None:
    if not path.startswith("$."):
        return None
    cursor: Any = payload
    for part in path[2:].split("."):
        if not isinstance(cursor, dict) or part not in cursor:
            return None
        cursor = cursor[part]
    if isinstance(cursor, (int, float)) and not isinstance(cursor, bool):
        return float(cursor)
    return None


# --- Pipeline assembly -------------------------------------------------------


def _load_config(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        cfg: dict[str, Any] = yaml.safe_load(f)
    return cfg


def _build_signals(raw_signals: list[dict[str, Any]]) -> list[SignalEntry]:
    return [SignalEntry(**s) for s in raw_signals]


def _build_mapping(raw_mapping: list[dict[str, Any]]) -> list[MappingEntry]:
    out: list[MappingEntry] = []
    for entry in raw_mapping:
        samples = [MappingSample(**s) for s in entry["samples"]]
        out.append(
            MappingEntry(
                edm_event=entry["edm_event"],
                samples=samples,
                behavior=BehaviorType(entry["behavior"]),
                strategy=AggregationStrategy(entry.get("strategy", "atomic_snapshot")),
                static_fields=entry.get("static_fields", {}),
            )
        )
    return out


async def main(config_path: Path, duration: float) -> int:
    cfg = _load_config(config_path)
    adapter_id = cfg["adapter"]["id"]
    transport_cfg = cfg["hardware"]["transport"]

    signals = _build_signals(cfg["signals"])
    mapping = _build_mapping(cfg["mapping"])

    # F6 — fail fast if the YAML is internally inconsistent.
    MappingEngine(signals=signals, mapping=mapping)

    registry = SignalRegistry()
    builder = EventBuilder(adapter_id=adapter_id, signals=signals)

    # ConsoleSink subscribes to every distinct edm_event from the mapping.
    distinct_events = sorted({m.edm_event for m in mapping})
    sink = ConsoleSink(
        name="console",
        subscriptions=[EventSubscription(n) for n in distinct_events],
    )
    sub_registry = EventSubscriberRegistry()
    sub_registry.register(sink)

    bus = EventBus(sub_registry)
    engine = BehaviorEngine(mapping, registry, builder, bus)

    ingress = IngressBuffer()
    transport = MqttTransport(
        broker=transport_cfg["broker"],
        port=int(transport_cfg["port"]),
        topic=transport_cfg["topic"],
    )

    # signal_id -> vendor_signal for fast extraction
    paths: dict[str, str] = {s.id: s.vendor_signal for s in signals if s.id is not None}

    async def on_raw(payload: bytes) -> None:
        await ingress.put(payload)

    transport.on_raw_message(on_raw)

    async def consumer() -> None:
        while True:
            raw, received_at = await ingress.get()
            try:
                payload = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                # bitShake also sends LWT "Online" / "Offline" — ignore non-JSON
                continue
            for signal_id, jpath in paths.items():
                value = _resolve_jsonpath(payload, jpath)
                if value is None:
                    continue
                registry.update(signal_id, SignalValue(value, received_at))
                engine.on_signal_update(signal_id)

    print(
        f"connecting to mqtt://{transport_cfg['broker']}:{transport_cfg['port']}  "
        f"topic={transport_cfg['topic']}  duration={duration}s"
    )
    print(f"subscribing to {len(distinct_events)} EDM events: {distinct_events}")
    print("-" * 78)

    await bus.start()
    await engine.start()
    transport_task = asyncio.create_task(transport.start())
    consumer_task = asyncio.create_task(consumer())

    try:
        await asyncio.sleep(duration)
    finally:
        await transport.stop()
        await engine.stop()
        await bus.stop()
        consumer_task.cancel()
        for t in (transport_task, consumer_task):
            try:
                await t
            except asyncio.CancelledError:
                pass

    print("-" * 78)
    if not sink.counts:
        print(f"no events emitted in {duration:.0f}s")
        return 1
    total = sum(sink.counts.values())
    print(f"emitted {total} events in {duration:.0f}s:")
    for name in distinct_events:
        print(f"  {name:<32}  {sink.counts.get(name, 0):>5}")
    return 0


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    p.add_argument("--duration", type=float, default=DEFAULT_DURATION_S)
    return p.parse_args()


if __name__ == "__main__":
    # aiomqtt wraps paho, which calls loop.add_reader/add_writer — these are
    # only implemented by SelectorEventLoop on Windows (ProactorEventLoop is
    # default since 3.8 and raises NotImplementedError).
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    args = _parse_args()
    raise SystemExit(asyncio.run(main(args.config, args.duration)))
