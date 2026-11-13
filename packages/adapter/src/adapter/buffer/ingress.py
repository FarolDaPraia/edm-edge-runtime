"""Ingress Buffer.

Spec reference: EE-02-F2 / EE-07-F5-US1.

AC:
- AC1: ``put(raw)`` schreibt nur Raw-Bytes in eine asyncio.Queue.
- AC2: ``get()`` returnt ``(raw, received_at)``; ``received_at`` wird **nach**
  ``await self._queue.get()`` mit ``time_utils.utc_now()`` gestempelt
  (wall-clock UTC, nicht monotonic).
- AC3: ``received_at.tzinfo`` ist UTC.
- AC4: Nach ``get()`` ist die Nachricht aus der Queue entfernt.
"""

from __future__ import annotations

import asyncio
from datetime import datetime

from core.utils.time_utils import utc_now


class IngressBuffer:
    def __init__(self) -> None:
        self._queue: asyncio.Queue[bytes] = asyncio.Queue()

    async def put(self, raw: bytes) -> None:
        await self._queue.put(raw)

    async def get(self) -> tuple[bytes, datetime]:
        raw = await self._queue.get()
        return raw, utc_now()
