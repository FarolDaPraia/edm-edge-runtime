"""IngressBuffer tests (EE-07-F5-US1).

Deckt AC1–AC6 der User Story ab.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from adapter.buffer.ingress import IngressBuffer


@pytest.mark.asyncio
async def test_put_get_returns_same_bytes_with_utc_timestamp() -> None:
    """AC4: put() then get() returns the same bytes and a UTC datetime."""
    buf = IngressBuffer()
    await buf.put(b"payload-1")
    raw, received_at = await buf.get()
    assert raw == b"payload-1"
    assert isinstance(received_at, datetime)
    assert received_at.tzinfo is UTC


@pytest.mark.asyncio
async def test_received_at_is_stamped_after_drain() -> None:
    """AC2: received_at is stamped *after* the queue.get() awaits."""
    buf = IngressBuffer()
    await buf.put(b"x")
    fixed = datetime(2026, 5, 1, 12, 0, 0, tzinfo=UTC)
    with patch("adapter.buffer.ingress.utc_now", return_value=fixed) as mocked:
        raw, received_at = await buf.get()
    assert raw == b"x"
    assert received_at == fixed
    assert mocked.call_count == 1


@pytest.mark.asyncio
async def test_two_consecutive_gets_get_distinct_received_at() -> None:
    """AC5: two get() calls produce two distinct received_at stamps
    (timestamp is per drain, not per put)."""
    buf = IngressBuffer()
    await buf.put(b"a")
    await buf.put(b"b")
    t1 = datetime(2026, 5, 1, 12, 0, 0, tzinfo=UTC)
    t2 = t1 + timedelta(milliseconds=42)
    with patch("adapter.buffer.ingress.utc_now", side_effect=[t1, t2]):
        _, ra1 = await buf.get()
        _, ra2 = await buf.get()
    assert ra1 == t1
    assert ra2 == t2
    assert ra1 != ra2


@pytest.mark.asyncio
async def test_get_removes_from_queue_no_duplicates() -> None:
    """AC6: after get(), queue size shrinks by exactly one."""
    buf = IngressBuffer()
    await buf.put(b"only-one")
    assert buf._queue.qsize() == 1
    _ = await buf.get()
    assert buf._queue.qsize() == 0


@pytest.mark.asyncio
async def test_put_only_writes_bytes_unchanged() -> None:
    """AC1: put(raw: bytes) accepts the payload as-is, no transformation."""
    buf = IngressBuffer()
    payload = b"\x00\x01\x02-binary"
    await buf.put(payload)
    raw, _ = await buf.get()
    assert raw is payload  # exact same object reference
