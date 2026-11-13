# adapter/ingest/transport/base.py

"""TransportSource Basisklasse.

Spec reference: EE-02-F1-US1 TransportSource Abstraktion.

AC: Verbindungs- und empfangszuständig, payload-agnostisch.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable


class TransportSource(ABC):
    """Abstrakter Transport — kennt Protokoll, nicht Payload-Struktur."""

    @abstractmethod
    async def start(self) -> None: ...

    @abstractmethod
    async def stop(self) -> None: ...

    @abstractmethod
    def on_raw_message(self, callback: Callable[[bytes], Awaitable[None]]) -> None: ...
