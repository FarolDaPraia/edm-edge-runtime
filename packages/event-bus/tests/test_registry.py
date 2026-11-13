"""EE-07-F2-US2 — EventSubscriberRegistry + MiniApp Protocol tests."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest
from core.events import EDMEvent, EventSubscription, MiniApp
from event_bus import EventSubscriberRegistry


@dataclass
class _MockApp:
    name: str
    subscriptions: list[EventSubscription]
    received: list[EDMEvent] = field(default_factory=list)

    async def on_event(self, event: EDMEvent) -> None:
        self.received.append(event)


def test_mock_satisfies_protocol() -> None:
    app: MiniApp = _MockApp(name="A", subscriptions=[EventSubscription("X")])
    assert isinstance(app, MiniApp)


def test_register_and_get_subscribers() -> None:
    reg = EventSubscriberRegistry()
    a = _MockApp(name="A", subscriptions=[EventSubscription("VoltageMeasured")])
    b = _MockApp(name="B", subscriptions=[EventSubscription("VoltageMeasured")])
    c = _MockApp(name="C", subscriptions=[EventSubscription("CurrentMeasured")])
    reg.register(a)
    reg.register(b)
    reg.register(c)
    voltage_subs = reg.get_subscribers("VoltageMeasured")
    assert {s.name for s in voltage_subs} == {"A", "B"}
    current_subs = reg.get_subscribers("CurrentMeasured")
    assert {s.name for s in current_subs} == {"C"}
    assert reg.get_subscribers("Unknown") == []


def test_register_rejects_duplicate_name() -> None:
    reg = EventSubscriberRegistry()
    reg.register(_MockApp(name="A", subscriptions=[]))
    with pytest.raises(ValueError, match="Duplicate"):
        reg.register(_MockApp(name="A", subscriptions=[]))


def test_app_with_multiple_subscriptions() -> None:
    reg = EventSubscriberRegistry()
    multi = _MockApp(
        name="multi",
        subscriptions=[EventSubscription("X"), EventSubscription("Y")],
    )
    reg.register(multi)
    assert reg.get_subscribers("X") == [multi]
    assert reg.get_subscribers("Y") == [multi]
