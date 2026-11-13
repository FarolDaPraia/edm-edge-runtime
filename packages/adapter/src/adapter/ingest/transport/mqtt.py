# adapter/ingest/transport/mqtt.py

"""MQTT Transport (aiomqtt-basiert).

Spec reference: EE-07-F4-US2 MqttTransport Reimplementierung.
Migration von paho-mqtt (callback/sync) auf aiomqtt (async context manager).

Reconnect-Modell: aiomqtt 2.x kennt kein eingebautes `reconnect_interval` am
`Client`. Die kanonische Pattern (siehe sbtinstruments/aiomqtt README) ist eine
Outer-Retry-Loop, die bei `MqttError` schläft und neu verbindet. Der Wert aus
der Config steuert daher die Sleep-Dauer dieser Loop.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any, Protocol

import aiomqtt

from adapter.ingest.transport.base import TransportSource

RawMessageCallback = Callable[[bytes], Awaitable[None]]


class _AsyncCM(Protocol):
    async def __aenter__(self) -> Any: ...
    async def __aexit__(self, *exc_info: object) -> None: ...


class MqttClientFactory(Protocol):
    """Factory contract for `MqttTransport.client_factory`.

    Returns an async context manager whose `__aenter__` yields an object with
    a `messages` AsyncIterator and an awaitable `subscribe(topic)` method —
    matching `aiomqtt.Client`'s public surface used by the transport.
    """

    def __call__(self, hostname: str, port: int) -> _AsyncCM: ...


class MqttTransport(TransportSource):
    def __init__(
        self,
        broker: str,
        port: int,
        topic: str,
        reconnect_interval: float = 5.0,
        client_factory: MqttClientFactory | None = None,
    ) -> None:
        self._broker = broker
        self._port = port
        self._topic = topic
        self._reconnect_interval = reconnect_interval
        self._client_factory: MqttClientFactory = client_factory or aiomqtt.Client
        self._callback: RawMessageCallback | None = None
        self._task: asyncio.Task[None] | None = None
        self._stopping = False

    def on_raw_message(self, callback: RawMessageCallback) -> None:
        self._callback = callback

    async def start(self) -> None:
        if self._callback is None:
            raise RuntimeError("on_raw_message callback must be set before start()")
        self._task = asyncio.current_task()
        try:
            while not self._stopping:
                try:
                    async with self._client_factory(self._broker, self._port) as client:
                        await client.subscribe(self._topic)
                        messages: AsyncIterator[Any] = client.messages
                        async for message in messages:
                            await self._callback(bytes(message.payload))
                except aiomqtt.MqttError:
                    if self._stopping:
                        break
                    await asyncio.sleep(self._reconnect_interval)
        except asyncio.CancelledError:
            pass

    async def stop(self) -> None:
        self._stopping = True
        if self._task is None or self._task.done():
            return
        self._task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._task
