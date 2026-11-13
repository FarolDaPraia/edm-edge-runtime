"""EE-07-F3-US1 + F3-US2 — AppRegistry tests."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest
from core.events import EDMEvent, EventSubscription
from core.models import MeasurementEvent, Sample
from event_bus import EventBus, EventSubscriberRegistry
from miniapp import AppRegistry


def _event(name: str = "VoltageMeasured") -> EDMEvent:
    now = datetime.now(UTC)
    return MeasurementEvent(
        event_name=name,
        samples=[Sample(value=230.1, unit="V", timestamp=now)],
        received_at=now,
        source_adapter_id="test",
    )


@dataclass
class _ProtocolApp:
    """Satisfies `core.events.MiniApp` Protocol structurally — no ABC."""

    name: str
    subscriptions: list[EventSubscription]
    received: list[EDMEvent] = field(default_factory=list)
    raise_count: int = 0
    on_event_override: object = None

    async def on_event(self, event: EDMEvent) -> None:
        if self.on_event_override is not None:
            await self.on_event_override(event)
            return
        if self.raise_count > 0:
            self.raise_count -= 1
            raise RuntimeError("boom")
        self.received.append(event)


# --- F3-US1 ---------------------------------------------------------------


def test_register_is_single_call_and_subscribes() -> None:
    sub_reg = EventSubscriberRegistry()
    reg = AppRegistry(subscriber_registry=sub_reg)
    app = _ProtocolApp("app_a", [EventSubscription("VoltageMeasured")])
    reg.register(app)
    assert reg.get("app_a") is app
    assert sub_reg.get_subscribers("VoltageMeasured") == [app]


def test_register_rejects_duplicate() -> None:
    reg = AppRegistry()
    reg.register(_ProtocolApp("dup", []))
    with pytest.raises(ValueError, match="Duplicate"):
        reg.register(_ProtocolApp("dup", []))


@pytest.mark.asyncio
async def test_consumer_loop_delivers_via_queue() -> None:
    reg = AppRegistry()
    app = _ProtocolApp("a", [EventSubscription("X")])
    reg.register(app)
    await reg.start()
    try:
        reg.enqueue(app, _event("X"))
        for _ in range(50):
            if app.received:
                break
            await asyncio.sleep(0.01)
    finally:
        await reg.stop()
    assert len(app.received) == 1


@pytest.mark.asyncio
async def test_exception_in_on_event_does_not_kill_loop() -> None:
    reg = AppRegistry()
    app = _ProtocolApp("a", [EventSubscription("X")], raise_count=1)
    reg.register(app)
    await reg.start()
    try:
        reg.enqueue(app, _event("X"))  # raises inside on_event
        reg.enqueue(app, _event("X"))  # must still arrive
        for _ in range(50):
            if app.received:
                break
            await asyncio.sleep(0.01)
    finally:
        await reg.stop()
    assert len(app.received) == 1


@pytest.mark.asyncio
async def test_failing_app_does_not_block_others() -> None:
    reg = AppRegistry()
    bad = _ProtocolApp("bad", [EventSubscription("X")], raise_count=5)
    good = _ProtocolApp("good", [EventSubscription("X")])
    reg.register(bad)
    reg.register(good)
    await reg.start()
    try:
        reg.enqueue(bad, _event("X"))
        reg.enqueue(good, _event("X"))
        for _ in range(50):
            if good.received:
                break
            await asyncio.sleep(0.01)
    finally:
        await reg.stop()
    assert len(good.received) == 1


@pytest.mark.asyncio
async def test_stop_cancels_all_consumer_tasks() -> None:
    reg = AppRegistry()
    reg.register(_ProtocolApp("a", []))
    reg.register(_ProtocolApp("b", []))
    await reg.start()
    await reg.stop()
    assert reg._tasks == {}


def test_enqueue_drop_oldest_per_app_queue() -> None:
    from miniapp.registry import APP_QUEUE_MAXSIZE

    reg = AppRegistry()
    app = _ProtocolApp("a", [EventSubscription("X")])
    reg.register(app)
    for _ in range(APP_QUEUE_MAXSIZE):
        reg.enqueue(app, _event("X"))
    assert reg._dropped_count("a") == 0
    reg.enqueue(app, _event("X"))
    assert reg._dropped_count("a") == 1


# --- F3-US2 — EventBus → AppRegistry integration --------------------------


@pytest.mark.asyncio
async def test_eventbus_dispatches_via_app_registry() -> None:
    reg = AppRegistry()
    app = _ProtocolApp("a", [EventSubscription("VoltageMeasured")])
    reg.register(app)
    bus = EventBus(reg.subscriber_registry, app_registry=reg)

    await reg.start()
    await bus.start()
    try:
        bus.publish(_event("VoltageMeasured"))
        for _ in range(50):
            if app.received:
                break
            await asyncio.sleep(0.01)
    finally:
        await bus.stop()
        await reg.stop()
    assert len(app.received) == 1
    assert app.received[0].event_name == "VoltageMeasured"


@pytest.mark.asyncio
async def test_eventbus_does_not_block_on_slow_app() -> None:
    reg = AppRegistry()
    slow = _ProtocolApp("slow", [EventSubscription("X")])

    async def _slow(_e: EDMEvent) -> None:
        await asyncio.sleep(0.5)
        slow.received.append(_e)

    slow.on_event_override = _slow
    reg.register(slow)
    bus = EventBus(reg.subscriber_registry, app_registry=reg)

    await reg.start()
    await bus.start()
    try:
        for _ in range(3):
            bus.publish(_event("X"))
        await asyncio.sleep(0.05)
        # All 3 enqueued near-instantly; slow consumer-loop hasn't drained yet.
        assert reg._queue_for("slow").qsize() >= 1
    finally:
        await bus.stop()
        await reg.stop()
