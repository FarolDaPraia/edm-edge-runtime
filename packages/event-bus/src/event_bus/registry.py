# event_bus/registry.py

"""EventSubscriberRegistry — Subscription-Verwaltung für `MiniApp` Protocol.

Spec reference: EE-07-F2-US2.

Registry kennt nur das `MiniApp` Protocol — keine konkrete MiniApp-Klasse, kein
Import aus `miniapp_frame`.
"""

from __future__ import annotations

from core.events import MiniApp


class EventSubscriberRegistry:
    def __init__(self) -> None:
        self._apps: dict[str, MiniApp] = {}

    def register(self, app: MiniApp) -> None:
        if app.name in self._apps:
            raise ValueError(f"Duplicate MiniApp name: {app.name}")
        self._apps[app.name] = app

    def get_subscribers(self, event_name: str) -> list[MiniApp]:
        return [
            app
            for app in self._apps.values()
            if any(s.event_name == event_name for s in app.subscriptions)
        ]

    def all(self) -> list[MiniApp]:
        return list(self._apps.values())
