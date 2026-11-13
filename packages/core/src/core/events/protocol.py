# core/src/core/events/protocol.py

"""`MiniApp` Protocol — Plugin-Schnittstelle aus Sicht des EventBus.

Referenz: EE-07-F2-US2 (Protocol statt Klassenkopplung) + 3G Mini-App Framework.

Der EventBus + EventSubscriberRegistry kennen *nur* dieses Protocol — keine
konkreten MiniApp-Klassen, kein Import aus `miniapp_frame`. Konkrete MiniApps
(z.B. `miniapp_frame.MiniApp` ABC) implementieren es strukturell.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from core.events.edm_event import EDMEvent
from core.events.subscription import EventSubscription


@runtime_checkable
class MiniApp(Protocol):
    name: str
    subscriptions: list[EventSubscription]

    async def on_event(self, event: EDMEvent) -> None: ...
