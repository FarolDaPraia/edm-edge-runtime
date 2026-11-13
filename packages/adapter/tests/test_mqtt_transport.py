"""EE-07-F4-US2 — MqttTransport (aiomqtt) unit tests.

Mock-Factory liefert einen async context manager mit `messages`-AsyncIterator
gemäß `MqttClientFactory` Protocol.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass, field
from typing import Any

import aiomqtt
import pytest
from adapter.ingest.transport.mqtt import MqttTransport


@dataclass
class _FakeMessage:
    payload: bytes


@dataclass
class _FakeClient:
    payloads: Iterable[bytes]
    subscribed: list[str] = field(default_factory=list)
    closed: asyncio.Event = field(default_factory=asyncio.Event)
    raise_after: int | None = None  # raise MqttError after N messages

    async def __aenter__(self) -> _FakeClient:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        self.closed.set()

    async def subscribe(self, topic: str) -> None:
        self.subscribed.append(topic)

    @property
    def messages(self) -> AsyncIterator[_FakeMessage]:
        return self._iter()

    async def _iter(self) -> AsyncIterator[_FakeMessage]:
        for p in self.payloads:
            yield _FakeMessage(p)
        if self.raise_after is not None:
            raise aiomqtt.MqttError("simulated drop")
        # idle until cancelled
        await asyncio.Event().wait()


def _factory_returning(client: _FakeClient) -> Any:
    def factory(hostname: str, port: int) -> _FakeClient:
        return client

    return factory


@pytest.mark.asyncio
async def test_start_requires_callback() -> None:
    transport = MqttTransport("h", 1883, "t", client_factory=_factory_returning(_FakeClient([])))
    with pytest.raises(RuntimeError, match="on_raw_message"):
        await transport.start()


@pytest.mark.asyncio
async def test_payloads_are_forwarded_as_bytes() -> None:
    received: list[bytes] = []

    async def on_msg(payload: bytes) -> None:
        received.append(payload)
        if len(received) == 2:
            asyncio.get_running_loop().call_soon(asyncio.create_task, _stop(transport))

    client = _FakeClient(payloads=[b'{"a":1}', b'{"a":2}'])
    transport = MqttTransport("h", 1883, "topic/x", client_factory=_factory_returning(client))
    transport.on_raw_message(on_msg)

    async def _stop(t: MqttTransport) -> None:
        await t.stop()

    await asyncio.wait_for(transport.start(), timeout=2.0)

    assert received == [b'{"a":1}', b'{"a":2}']
    assert client.subscribed == ["topic/x"]
    assert client.closed.is_set()


@pytest.mark.asyncio
async def test_stop_cancels_running_loop() -> None:
    received: list[bytes] = []

    async def on_msg(payload: bytes) -> None:
        received.append(payload)

    client = _FakeClient(payloads=[b"once"])
    transport = MqttTransport("h", 1883, "t", client_factory=_factory_returning(client))
    transport.on_raw_message(on_msg)

    task = asyncio.create_task(transport.start())
    await asyncio.sleep(0.05)
    await transport.stop()
    await asyncio.wait_for(task, timeout=1.0)
    assert task.done()
    assert client.closed.is_set()


@pytest.mark.asyncio
async def test_reconnect_interval_drives_retry_after_mqtt_error() -> None:
    received: list[bytes] = []

    async def on_msg(payload: bytes) -> None:
        received.append(payload)

    # First connect: emit one message then raise. Second connect: emit one
    # more, then we stop. Two distinct fake clients via a stateful factory.
    clients = [
        _FakeClient(payloads=[b"first"], raise_after=1),
        _FakeClient(payloads=[b"second"]),
    ]
    iterator = iter(clients)

    def factory(hostname: str, port: int) -> _FakeClient:
        return next(iterator)

    transport = MqttTransport("h", 1883, "t", reconnect_interval=0.0, client_factory=factory)
    transport.on_raw_message(on_msg)

    task = asyncio.create_task(transport.start())
    # wait for both reconnect cycles to have produced a message
    for _ in range(50):
        if len(received) >= 2:
            break
        await asyncio.sleep(0.02)
    await transport.stop()
    await asyncio.wait_for(task, timeout=1.0)

    assert received == [b"first", b"second"]
