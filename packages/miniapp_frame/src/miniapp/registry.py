# miniapp_frame/src/miniapp/registry.py

"""AppRegistry — Lifecycle + Consumer-Loop pro MiniApp.

Spec reference: EE-07-F3-US1 / F3-US2, 3G Section 3.3.

`AppRegistry.register(app)` ist der einzige externe Registrierungspunkt:
- Speichert App + app-eigene `asyncio.Queue` (drop-oldest pro App)
- Ruft intern `EventSubscriberRegistry.register(app)` (Subscriptions aus
  `app.subscriptions`)

`AppRegistry.start()` spawnt pro App einen isolierten Consumer-Loop, der via
`asyncio.Queue` Events liest und `await app.on_event(event)` aufruft. Exception
in `on_event()` wird per Iteration gefangen — Loop läuft weiter, App wird nicht
deregistriert.

`EE-03-F5` Override-Detection bleibt erhalten (`get_subscriptions`-Override
verboten).
"""

from __future__ import annotations

import asyncio
import logging

from core.events import EDMEvent, EventSubscription
from core.events import MiniApp as MiniAppProto
from event_bus import EventSubscriberRegistry

from miniapp.base import MiniApp as MiniAppABC

logger = logging.getLogger(__name__)

APP_QUEUE_MAXSIZE = 100


class AppRegistry:
    def __init__(self, subscriber_registry: EventSubscriberRegistry | None = None) -> None:
        self._apps: dict[str, MiniAppProto] = {}
        self._queues: dict[str, asyncio.Queue[EDMEvent]] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._subscribers = subscriber_registry or EventSubscriberRegistry()
        self._dropped: dict[str, int] = {}

    @property
    def subscriber_registry(self) -> EventSubscriberRegistry:
        return self._subscribers

    def register(self, app: MiniAppProto) -> None:
        """EE-07-F3-US1 — single entry point for app registration.

        Stores the app, allocates its bounded queue, and forwards subscriptions
        to the EventSubscriberRegistry. F8 wiring calls this once per app.

        EE-03-F5 override-detection only applies to ABC-derived apps (the
        dataclass/Protocol path doesn't override `get_subscriptions`).
        """
        if isinstance(app, MiniAppABC):
            if type(app).get_subscriptions is not MiniAppABC.get_subscriptions:
                raise ValueError(
                    f"App `{app.name}` überschreibt `get_subscriptions()` — "
                    "nicht mehr erlaubt seit EE-03-F5. Subscriptions ausschließlich "
                    "in `app.yaml` deklarieren."
                )
        name = app.name
        if name in self._apps:
            raise ValueError(f"Duplicate application_name: {name}")
        self._apps[name] = app
        self._queues[name] = asyncio.Queue(maxsize=APP_QUEUE_MAXSIZE)
        self._dropped[name] = 0
        self._subscribers.register(app)

    def get(self, name: str) -> MiniAppProto | None:
        return self._apps.get(name)

    def all(self) -> list[MiniAppProto]:
        return list(self._apps.values())

    def enqueue(self, app: MiniAppProto, event: EDMEvent) -> None:
        """EE-07-F3-US2 — EventBus dispatch entry point.

        Pushes the event into the app-private queue. Drop-oldest on overflow —
        a slow app does not block others (its own queue overflows).
        """
        name = app.name
        queue = self._queues.get(name)
        if queue is None:
            raise ValueError(f"App `{name}` not registered")
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            queue.put_nowait(event)
            self._dropped[name] += 1
            logger.warning(
                "AppRegistry overflow: oldest event dropped",
                extra={
                    "app_name": name,
                    "drop_count": self._dropped[name],
                    "event_name": event.event_name,
                },
            )

    async def start(self) -> None:
        for name, app in self._apps.items():
            if name in self._tasks:
                continue
            queue = self._queues[name]
            self._tasks[name] = asyncio.create_task(self._consumer_loop(app, queue))

    async def stop(self) -> None:
        for task in self._tasks.values():
            task.cancel()
        for task in self._tasks.values():
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._tasks.clear()

    async def _consumer_loop(self, app: MiniAppProto, queue: asyncio.Queue[EDMEvent]) -> None:
        while True:
            event = await queue.get()
            try:
                await app.on_event(event)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception(
                    "App.on_event raised — consumer-loop continues",
                    extra={
                        "app_name": app.name,
                        "event_name": event.event_name,
                    },
                )

    async def dispatch_command(self, command: object) -> object:
        raise NotImplementedError  # EE-04-F4-US3

    # ------------------------------------------------------------------
    # Test helper — exposed only for unit tests verifying queue depths.
    # ------------------------------------------------------------------
    def _queue_for(self, app_name: str) -> asyncio.Queue[EDMEvent]:
        return self._queues[app_name]

    def _dropped_count(self, app_name: str) -> int:
        return self._dropped[app_name]


# EE-07-F3-US1 contract guard: keep the EventSubscription import alive even if
# tests don't reference it directly — it is part of the public surface used by
# MiniApp Protocol implementations.
_ = EventSubscription
