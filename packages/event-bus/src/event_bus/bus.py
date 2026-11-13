# event_bus/bus.py

"""EDM Event Bus — asyncio In-Process Event-Backbone.

Spec reference: EE-07-F2-US1, EE-07-F3-US2 (AppRegistry-Dispatch).

- Bounded `asyncio.Queue` (maxsize=1000) mit drop-oldest bei Overflow
- Dispatch via `AppRegistry.enqueue(app, event)` — Bus ruft `on_event` nicht
  mehr direkt; jede App hat ihre eigene bounded Queue im AppRegistry, die der
  AppRegistry-Consumer-Loop konsumiert
- Match `event.event_name` gegen `subscription.event_name` weiterhin via
  `EventSubscriberRegistry.get_subscribers()`
"""

from __future__ import annotations

import asyncio
import logging
from typing import Protocol

from core.events import EDMEvent, MiniApp

logger = logging.getLogger(__name__)

QUEUE_MAXSIZE = 1000


class _SubscriberSource(Protocol):
    """Subscription-Filter: liefert Apps für einen `event_name`."""

    def get_subscribers(self, event_name: str) -> list[MiniApp]: ...


class _AppRegistry(Protocol):
    """Pro-App-Queue-Sink: AppRegistry-Vertrag aus EE-07-F3-US2."""

    def enqueue(self, app: MiniApp, event: EDMEvent) -> None: ...


class EventBus:
    def __init__(
        self,
        subscribers: _SubscriberSource,
        app_registry: _AppRegistry | None = None,
    ) -> None:
        self._queue: asyncio.Queue[EDMEvent] = asyncio.Queue(maxsize=QUEUE_MAXSIZE)
        self._subscribers = subscribers
        self._app_registry = app_registry
        self._dispatch_task: asyncio.Task[None] | None = None
        self._delivery_tasks: set[asyncio.Task[None]] = set()
        self._dropped_count = 0

    def publish(self, event: EDMEvent) -> None:
        """Non-blocking publish. Bei `QueueFull`: ältestes Element verwerfen."""
        try:
            self._queue.put_nowait(event)
        except asyncio.QueueFull:
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            self._queue.put_nowait(event)
            self._dropped_count += 1
            logger.warning(
                "EventBus overflow: oldest event dropped",
                extra={"drop_count": self._dropped_count, "event_name": event.event_name},
            )

    async def start(self) -> None:
        if self._dispatch_task is not None:
            raise RuntimeError("EventBus already started")
        self._dispatch_task = asyncio.create_task(self._dispatch_loop())

    async def stop(self) -> None:
        if self._dispatch_task is None:
            return
        self._dispatch_task.cancel()
        try:
            await self._dispatch_task
        except asyncio.CancelledError:
            pass
        self._dispatch_task = None

    async def _dispatch_loop(self) -> None:
        try:
            while True:
                event = await self._queue.get()
                for app in self._subscribers.get_subscribers(event.event_name):
                    if self._app_registry is not None:
                        # F3-US2: enqueue into app-private queue (drop-oldest per app)
                        self._app_registry.enqueue(app, event)
                    else:
                        # F2-US1 fallback (legacy / tests without AppRegistry):
                        # spawn per-app delivery task with isolated exception handling.
                        task = asyncio.create_task(self._deliver(app, event))
                        self._delivery_tasks.add(task)
                        task.add_done_callback(self._delivery_tasks.discard)
        except asyncio.CancelledError:
            raise

    async def _deliver(self, app: MiniApp, event: EDMEvent) -> None:
        try:
            await app.on_event(event)
        except Exception:
            logger.exception(
                "App raised in on_event",
                extra={
                    "app_name": getattr(app, "name", "<unknown>"),
                    "event_name": event.event_name,
                },
            )
