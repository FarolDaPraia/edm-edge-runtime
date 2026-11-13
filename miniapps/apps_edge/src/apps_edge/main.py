# miniapps/apps_edge/src/apps_edge/main.py

"""EE-08-F9-US1 — Edge-Entrypoint mit Connector-Client-Lifecycle.

Komposition aller EE-07-Komponenten + EE-08 Connector Client zu einem
lauffähigen End-to-End-Prozess:

    bitShake MqttTransport -> IngressBuffer -> [_ingest_loop] -> SignalRegistry
        -> BehaviorEngine -> EventBus -> AppRegistry -> BitShakeConsoleApp
            -> ConnectorClient -> IoTCoreTransport -> AWS IoT Core

Lifecycle (start, EE-08-F9-US1 AC5) — strikte Bottom-Up-Initialisierung:
    1) connector.start()        (Transport+IoT-Connect bereit)
    2) bus.start()              (EventBus-Dispatch ready)
    3) app_registry.start()     (Apps consumer-loops, dürfen submit())
    4) engine.start()           (BehaviorEngine, Events fließen)
    5) ingest_task              (Ingress-Buffer-Consumer)
    6) bitshake_transport.start()  (bitShake-MQTT-Source, blocking)

Lifecycle (stop, AC6) — asymmetrisch invers:
    bitshake_transport.stop() -> ingest_task.cancel() -> engine.stop()
    -> app_registry.stop()  (Apps drainen ihre Queues; Connector noch aktiv)
    -> bus.stop() -> connector.stop()

Begründung der Asymmetrie (AC6b): connector.stop() steht erst nach
app_registry.stop(), damit Apps ihre letzten in-flight submit()-Calls noch
durchbringen können, bevor der Transport zumacht.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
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
from bitshake_console import BitShakeConsoleApp
from connector_client.client import ConnectorClient
from connector_client.config import load_connector_config
from connector_client.transport import IoTCoreTransport
from core.signals.enums import AggregationStrategy, BehaviorType
from event_bus import EventBus
from miniapp import AppRegistry

logger = logging.getLogger(__name__)

DEFAULT_CONFIG = Path("hw_adapters/bitShake/config.yaml")
DEFAULT_CONNECTOR_CONFIG = Path("/etc/edm/connector.yaml")


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        cfg: dict[str, Any] = yaml.safe_load(f)
    return cfg


def _build_signals(raw: list[dict[str, Any]]) -> list[SignalEntry]:
    return [SignalEntry(**s) for s in raw]


def _build_mapping(raw: list[dict[str, Any]]) -> list[MappingEntry]:
    out: list[MappingEntry] = []
    for entry in raw:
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


async def _ingest_loop(
    buffer: IngressBuffer,
    paths: dict[str, str],
    registry: SignalRegistry,
    engine: BehaviorEngine,
) -> None:
    while True:
        raw, received_at = await buffer.get()
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        for signal_id, jpath in paths.items():
            value = _resolve_jsonpath(payload, jpath)
            if value is None:
                continue
            registry.update(signal_id, SignalValue(value, received_at))
            engine.on_signal_update(signal_id)


async def run(
    config_path: Path,
    connector_config_path: Path,
    duration: float | None = None,
) -> int:
    cfg = _load_yaml(config_path)
    adapter_id: str = cfg["adapter"]["id"]
    transport_cfg = cfg["hardware"]["transport"]

    signals = _build_signals(cfg["signals"])
    mapping = _build_mapping(cfg["mapping"])
    MappingEngine(signals=signals, mapping=mapping)

    registry = SignalRegistry()

    app_registry = AppRegistry()
    bus = EventBus(app_registry.subscriber_registry, app_registry=app_registry)

    builder = EventBuilder(adapter_id=adapter_id, signals=signals)
    engine = BehaviorEngine(mapping, registry, builder, bus)

    buffer = IngressBuffer()
    bitshake_transport = MqttTransport(
        broker=transport_cfg["broker"],
        port=int(transport_cfg["port"]),
        topic=transport_cfg["topic"],
        reconnect_interval=float(transport_cfg.get("reconnect_interval", 5.0)),
    )

    async def _on_raw(payload: bytes) -> None:
        await buffer.put(payload)

    bitshake_transport.on_raw_message(_on_raw)

    connector_config = load_connector_config(connector_config_path)
    iot_transport = IoTCoreTransport(
        endpoint=connector_config.cloud.endpoint,
        port=connector_config.cloud.port,
        ca_path=connector_config.cloud.tls.ca,
        cert_path=connector_config.cloud.tls.cert,
        key_path=connector_config.cloud.tls.key,
        client_id=connector_config.edm.connector_id,
    )
    connector = ConnectorClient(config=connector_config, transport=iot_transport)

    console_app = BitShakeConsoleApp(connector=connector)
    app_registry.register(console_app)

    paths = {s.id: s.vendor_signal for s in signals if s.id is not None}

    print(
        f"[apps_edge] connector -> "
        f"{connector_config.cloud.endpoint}:{connector_config.cloud.port}  "
        f"topic={connector_config.render_topic()}  app={console_app.name}",
        flush=True,
    )
    print(
        f"[apps_edge] mqtt://{transport_cfg['broker']}:{transport_cfg['port']}  "
        f"topic={transport_cfg['topic']}  app={console_app.name}",
        flush=True,
    )

    # Lifecycle start (AC5)
    await connector.start()
    await bus.start()
    await app_registry.start()
    await engine.start()
    ingest_task = asyncio.create_task(_ingest_loop(buffer, paths, registry, engine))

    try:
        if duration is None:
            await bitshake_transport.start()
        else:
            async with asyncio.timeout(duration):
                await bitshake_transport.start()
    except KeyboardInterrupt:
        print("\n[apps_edge] KeyboardInterrupt — shutting down", flush=True)
    except TimeoutError:
        print(f"\n[apps_edge] duration {duration}s elapsed — shutting down", flush=True)
    finally:
        # Lifecycle stop (AC6) — asymmetrisch (siehe Modul-Docstring + AC6b)
        await bitshake_transport.stop()
        ingest_task.cancel()
        try:
            await ingest_task
        except asyncio.CancelledError:
            pass
        await engine.stop()
        await app_registry.stop()
        await bus.stop()
        await connector.stop()

    return 0


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="EDM Edge Walking Skeleton")
    p.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    p.add_argument(
        "--connector-config",
        type=Path,
        default=DEFAULT_CONNECTOR_CONFIG,
        help="Pfad zur connector.yaml (EE-08-F8). Default /etc/edm/connector.yaml",
    )
    p.add_argument(
        "--duration",
        type=float,
        default=None,
        help="Auto-shutdown nach N Sekunden. Default: bis CTRL+C.",
    )
    return p.parse_args()


def main() -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        # cp1252 default on Windows can't encode unicode arrows in our log lines.
        for stream in (sys.stdout, sys.stderr):
            reconfigure = getattr(stream, "reconfigure", None)
            if reconfigure is not None:
                reconfigure(encoding="utf-8")

    logging.basicConfig(
        level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    args = _parse_args()
    try:
        rc = asyncio.run(run(args.config, args.connector_config, duration=args.duration))
    except KeyboardInterrupt:
        rc = 0
    raise SystemExit(rc)


if __name__ == "__main__":
    main()
