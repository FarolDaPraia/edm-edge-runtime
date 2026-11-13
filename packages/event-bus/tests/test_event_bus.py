"""EE-07-F2-US1 — EventBus tests with inline Mock-Subscribers.

Mock satisfies `MiniApp` Protocol structurally (`name`, `subscriptions`,
`on_event`) — no import from miniapp_frame needed.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest
from core.events import EDMEvent, EventSubscription, MiniApp
from core.models import MeasurementEvent, Sample
from event_bus import EventBus


def _event(name: str = "VoltageMeasured") -> EDMEvent:
    now = datetime.now(UTC)
    return MeasurementEvent(
        event_name=name,
        samples=[Sample(value=230.1, unit="V", timestamp=now)],
        received_at=now,
        source_adapter_id="test",
    )


@dataclass
class _MockApp:
    name: str
    subscriptions: list[EventSubscription]
    received: list[EDMEvent] = field(default_factory=list)
    raise_on_event: bool = False

    async def on_event(self, event: EDMEvent) -> None:
        if self.raise_on_event:
            raise RuntimeError("boom")
        self.received.append(event)


class _StaticRegistry:
    def __init__(self, apps: list[MiniApp]) -> None:
        self._apps = apps

    def get_subscribers(self, event_name: str) -> list[MiniApp]:
        return [a for a in self._apps if any(s.event_name == event_name for s in a.subscriptions)]


@pytest.mark.asyncio
async def test_publish_dispatches_to_matching_subscriber() -> None:
    app = _MockApp(name="A", subscriptions=[EventSubscription("VoltageMeasured")])
    bus = EventBus(_StaticRegistry([app]))
    await bus.start()
    try:
        bus.publish(_event())
        for _ in range(50):
            if app.received:
                break
            await asyncio.sleep(0.01)
    finally:
        await bus.stop()
    assert len(app.received) == 1
    assert app.received[0].event_name == "VoltageMeasured"


@pytest.mark.asyncio
async def test_publish_skips_non_matching_subscriber() -> None:
    a = _MockApp(name="A", subscriptions=[EventSubscription("VoltageMeasured")])
    b = _MockApp(name="B", subscriptions=[EventSubscription("CurrentMeasured")])
    bus = EventBus(_StaticRegistry([a, b]))
    await bus.start()
    try:
        bus.publish(_event("VoltageMeasured"))
        await asyncio.sleep(0.05)
    finally:
        await bus.stop()
    assert len(a.received) == 1
    assert len(b.received) == 0


@pytest.mark.asyncio
async def test_failing_app_does_not_block_others() -> None:
    bad = _MockApp(name="bad", subscriptions=[EventSubscription("X")], raise_on_event=True)
    good = _MockApp(name="good", subscriptions=[EventSubscription("X")])
    bus = EventBus(_StaticRegistry([bad, good]))
    await bus.start()
    try:
        bus.publish(_event("X"))
        for _ in range(50):
            if good.received:
                break
            await asyncio.sleep(0.01)
    finally:
        await bus.stop()
    assert len(good.received) == 1


@pytest.mark.asyncio
async def test_publish_is_non_blocking() -> None:
    bus = EventBus(_StaticRegistry([]))
    # No start() — publish must still not block; queue holds events.
    for _ in range(10):
        bus.publish(_event())


@pytest.mark.asyncio
async def test_overflow_drops_oldest() -> None:
    from event_bus.bus import QUEUE_MAXSIZE

    app = _MockApp(name="A", subscriptions=[EventSubscription("X")])
    bus = EventBus(_StaticRegistry([app]))
    # No start() — queue fills to maxsize, next publish triggers drop-oldest.
    for _ in range(QUEUE_MAXSIZE):
        bus.publish(_event("X"))
    assert bus._dropped_count == 0
    bus.publish(_event("X"))
    assert bus._dropped_count == 1


@pytest.mark.asyncio
async def test_double_start_raises() -> None:
    bus = EventBus(_StaticRegistry([]))
    await bus.start()
    try:
        with pytest.raises(RuntimeError, match="already started"):
            await bus.start()
    finally:
        await bus.stop()


@pytest.mark.asyncio
async def test_stop_without_start_is_noop() -> None:
    bus = EventBus(_StaticRegistry([]))
    await bus.stop()  # should not raise
