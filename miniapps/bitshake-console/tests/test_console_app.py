"""EE-07-F9-US1 — BitShakeConsoleApp tests."""

from __future__ import annotations

import io
from datetime import UTC, datetime

import pytest
from bitshake_console import BITSHAKE_EVENT_NAMES, BitShakeConsoleApp
from core.events import EventSubscription, MiniApp
from core.models import MeasurementEvent, Sample


def test_satisfies_miniapp_protocol() -> None:
    app = BitShakeConsoleApp()
    assert isinstance(app, MiniApp)
    assert app.name == "bitshake_console"


def test_subscriptions_match_all_seven_bitshake_events() -> None:
    app = BitShakeConsoleApp()
    sub_names = {s.event_name for s in app.subscriptions}
    assert sub_names == set(BITSHAKE_EVENT_NAMES)
    assert all(isinstance(s, EventSubscription) for s in app.subscriptions)


@pytest.mark.asyncio
async def test_voltage_measured_formatted_on_stdout() -> None:
    buf = io.StringIO()
    app = BitShakeConsoleApp(stream=buf)
    t = datetime(2026, 5, 2, 10, 5, 30, 990_000, tzinfo=UTC)
    event = MeasurementEvent(
        event_name="VoltageMeasured",
        samples=[
            Sample(value=226.8, unit="V", phase="L1", timestamp=t),
            Sample(value=227.6, unit="V", phase="L2", timestamp=t),
            Sample(value=227.3, unit="V", phase="L3", timestamp=t),
        ],
        received_at=t,
        source_adapter_id="bitShake",
    )
    await app.on_event(event)
    out = buf.getvalue()
    assert "VoltageMeasured" in out
    assert "L1=226.8V" in out
    assert "L2=227.6V" in out
    assert "L3=227.3V" in out
    # ISO-8601 with millisecond precision
    assert "2026-05-02T10:05:30.990" in out


@pytest.mark.asyncio
async def test_static_fields_appended_when_present() -> None:
    buf = io.StringIO()
    app = BitShakeConsoleApp(stream=buf)
    t = datetime.now(UTC)
    event = MeasurementEvent(
        event_name="CumulativeActiveEnergyRead",
        samples=[Sample(value=3043.873, unit="kWh", timestamp=t)],
        received_at=t,
        source_adapter_id="bitShake",
        static_fields={"direction": "IMPORT"},
    )
    await app.on_event(event)
    out = buf.getvalue()
    assert "CumulativeActiveEnergyRead" in out
    assert "static=" in out
    assert "IMPORT" in out


@pytest.mark.asyncio
async def test_unset_phase_renders_underscore_fallback() -> None:
    buf = io.StringIO()
    app = BitShakeConsoleApp(stream=buf)
    t = datetime.now(UTC)
    event = MeasurementEvent(
        event_name="FrequencyMeasured",
        samples=[Sample(value=49.9, unit="Hz", timestamp=t)],
        received_at=t,
        source_adapter_id="bitShake",
    )
    await app.on_event(event)
    out = buf.getvalue()
    assert "_=49.9Hz" in out


@pytest.mark.asyncio
async def test_without_connector_works_as_print_sink() -> None:
    """F6-US1 AC4/AC6: backward-compat with EE-07 (no connector → print only)."""

    buf = io.StringIO()
    app = BitShakeConsoleApp(stream=buf)
    assert app.connector is None
    t = datetime.now(UTC)
    event = MeasurementEvent(
        event_name="FrequencyMeasured",
        samples=[Sample(value=50.0, unit="Hz", timestamp=t)],
        received_at=t,
        source_adapter_id="bitShake",
    )
    await app.on_event(event)
    assert "FrequencyMeasured" in buf.getvalue()


@pytest.mark.asyncio
async def test_with_connector_invokes_submit_with_application_name() -> None:
    """F6-US1 AC1/AC2/AC3/AC7: connector field, APPLICATION_NAME, on_event submits."""
    from unittest.mock import AsyncMock

    buf = io.StringIO()
    mock_connector = AsyncMock()
    app = BitShakeConsoleApp(stream=buf, connector=mock_connector)

    t = datetime.now(UTC)
    event = MeasurementEvent(
        event_name="VoltageMeasured",
        samples=[Sample(value=230.0, unit="V", phase="L1", timestamp=t)],
        received_at=t,
        source_adapter_id="bitShake",
    )
    await app.on_event(event)

    # Print-Pfad
    assert "VoltageMeasured" in buf.getvalue()
    # Submit-Pfad
    mock_connector.submit.assert_awaited_once_with(
        application_name="bitshake_console",
        events=[event],
    )
