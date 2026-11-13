"""EE-07-F4-US3 — Manual integration test against bitShake MT631.

Listens on the configured broker for 30 seconds, prints every received MQTT
payload and a final summary. Verifies the transport layer in isolation —
the full walking-skeleton smoke test is EE-07-F10.

Usage:
    uv run python scripts/test_mqtt_transport.py
    uv run python scripts/test_mqtt_transport.py --broker 192.168.178.63 --topic "tele/smr/#"

Requirements:
    - Local MQTT broker reachable at the configured address
    - bitShake MT631 connected and publishing

Not run in CI.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from adapter.ingest.transport.mqtt import MqttTransport

DEFAULT_BROKER = "192.168.178.63"
DEFAULT_PORT = 1883
DEFAULT_TOPIC = "tele/smr/#"
DEFAULT_DURATION_S = 30.0


async def main(broker: str, port: int, topic: str, duration: float) -> int:
    received: list[bytes] = []

    async def on_msg(payload: bytes) -> None:
        received.append(payload)
        preview = payload[:120].decode("utf-8", errors="replace")
        print(f"[{len(received):>3}] {len(payload):>5}B  {preview}")

    transport = MqttTransport(broker=broker, port=port, topic=topic)
    transport.on_raw_message(on_msg)

    print(f"connecting to mqtt://{broker}:{port}  topic={topic}  duration={duration}s")
    task = asyncio.create_task(transport.start())
    try:
        await asyncio.sleep(duration)
    finally:
        await transport.stop()
        await task

    print()
    print(f"received {len(received)} message(s) in {duration:.0f}s")
    if received:
        print(f"first payload preview: {received[0][:200]!r}")
    return 0 if len(received) >= 1 else 1


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--broker", default=DEFAULT_BROKER)
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--topic", default=DEFAULT_TOPIC)
    p.add_argument("--duration", type=float, default=DEFAULT_DURATION_S)
    return p.parse_args()


if __name__ == "__main__":
    # aiomqtt wraps paho, which calls loop.add_reader/add_writer — these are
    # only implemented by SelectorEventLoop on Windows (ProactorEventLoop is
    # default since 3.8 and raises NotImplementedError).
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    args = _parse_args()
    raise SystemExit(asyncio.run(main(args.broker, args.port, args.topic, args.duration)))
