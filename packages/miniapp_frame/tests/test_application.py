"""EE-10-F4-US1 — Multi-Application-Pattern unit tests."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest
from core.events import EDMEvent
from miniapp import Application, MiniApp


class _RecordingSubmitter:
    """In-memory ReportSubmitter — counts calls and records call args."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, list[Any]]] = []

    async def submit(self, application_name: str, events: Sequence[Any]) -> None:
        self.calls.append((application_name, list(events)))


class _PvLikeApp(MiniApp):
    APPLICATION_NAME = "pv_monitoring_test"

    async def on_event(self, event: EDMEvent) -> None: ...


def test_register_application_creates_distinct_instances() -> None:
    submitter = _RecordingSubmitter()
    app = _PvLikeApp()

    measurement = app.register_application("pv_measurement", submitter)
    domain = app.register_application("pv_domain_events", submitter)

    assert isinstance(measurement, Application)
    assert isinstance(domain, Application)
    assert measurement is not domain
    assert measurement.application_name == "pv_measurement"
    assert domain.application_name == "pv_domain_events"


def test_register_application_is_idempotent_per_name() -> None:
    """Repeated registration with the same name returns the same Application."""
    submitter = _RecordingSubmitter()
    app = _PvLikeApp()

    a = app.register_application("pv_measurement", submitter)
    b = app.register_application("pv_measurement", submitter)
    assert a is b


def test_applications_listing_returns_registered_in_order() -> None:
    submitter = _RecordingSubmitter()
    app = _PvLikeApp()
    m = app.register_application("pv_measurement", submitter)
    d = app.register_application("pv_domain_events", submitter)
    assert app.applications() == [m, d]


@pytest.mark.asyncio
async def test_application_submit_routes_via_application_name() -> None:
    """US1-AC3: submitter is called with the correct application_name."""
    submitter = _RecordingSubmitter()
    app = _PvLikeApp()
    measurement = app.register_application("pv_measurement", submitter)
    domain = app.register_application("pv_domain_events", submitter)

    await measurement.submit_events([{"event_name": "ActivePowerMeasured"}])
    await domain.submit_events([{"event_name": "DeviceStatusChanged"}])

    assert [call[0] for call in submitter.calls] == [
        "pv_measurement",
        "pv_domain_events",
    ]


@pytest.mark.asyncio
async def test_application_submit_skips_empty_event_lists() -> None:
    """No-op flush — empty lists do not produce a wire-level report."""
    submitter = _RecordingSubmitter()
    app = _PvLikeApp()
    application = app.register_application("pv_measurement", submitter)

    await application.submit_events([])
    assert submitter.calls == []


@pytest.mark.asyncio
async def test_two_applications_drive_independent_sequence_in_submitter() -> None:
    """US1-AC2+AC4: each application_name keeps its own sequence in the submitter.

    The Application itself stays stateless wrt. sequence numbers — those are
    held by the submitter (ConnectorClient ReportAssembler in production). The
    test simulates this by counting submits per name.
    """

    class _SequenceCountingSubmitter:
        def __init__(self) -> None:
            self.counts: dict[str, int] = {}

        async def submit(self, application_name: str, events: Sequence[Any]) -> None:
            self.counts[application_name] = self.counts.get(application_name, 0) + 1

    submitter = _SequenceCountingSubmitter()
    app = _PvLikeApp()
    measurement = app.register_application("pv_measurement", submitter)
    domain = app.register_application("pv_domain_events", submitter)

    for _ in range(3):
        await measurement.submit_events([{"x": 1}])
    for _ in range(2):
        await domain.submit_events([{"x": 1}])

    assert submitter.counts == {"pv_measurement": 3, "pv_domain_events": 2}
