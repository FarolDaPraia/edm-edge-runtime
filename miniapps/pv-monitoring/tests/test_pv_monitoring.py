"""EE-10-F4 — PvMonitoringApp tests (US2/US3/US4)."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import pytest
from core.events import EDMEvent
from core.models.measurement import MeasurementEvent, Sample
from core.models.pv_events import DeviceStatusChanged, FaultDetected
from core.signals.enums import DeviceStatus
from miniapp import ReportSubmitter
from pv_monitoring import (
    DOMAIN_EVENT_NAMES,
    MEASUREMENT_EVENT_NAMES,
    PvMonitoringApp,
)

# --- Helpers ---------------------------------------------------------------


class _RecordingSubmitter:
    """Mock ConnectorClient — counts and records submit calls."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, list[Any]]] = []

    async def submit(self, application_name: str, events: Sequence[Any]) -> None:
        self.calls.append((application_name, list(events)))

    def by_app(self, application_name: str) -> list[list[Any]]:
        return [evs for name, evs in self.calls if name == application_name]


def _measurement_event(name: str = "ActivePowerMeasured", value: float = 12.34) -> MeasurementEvent:
    now = datetime.now(tz=UTC)
    return MeasurementEvent(
        event_name=name,
        samples=[Sample(value=value, unit="kW", timestamp=now)],
        received_at=now,
        source_adapter_id="sun2000-pv",
    )


def _device_status_event(
    status: DeviceStatus = DeviceStatus.FAULT,
    previous: DeviceStatus | None = DeviceStatus.RUNNING,
) -> DeviceStatusChanged:
    return DeviceStatusChanged(
        status=status,
        previous_status=previous,
        received_at=datetime.now(tz=UTC),
    )


def _fault_event(code: int = 2) -> FaultDetected:
    return FaultDetected(
        fault_code=code,
        fault_description="Grid undervoltage",
        received_at=datetime.now(tz=UTC),
    )


# --- US2: Grundstruktur ----------------------------------------------------


def test_app_subscribes_to_all_five_event_names() -> None:
    """US2-AC4: subscribes to all 5 event names exposed by the SUN2000 stack."""
    app = PvMonitoringApp(submitter=_RecordingSubmitter())
    names = sorted(s.event_name for s in app.subscriptions)
    assert names == sorted(MEASUREMENT_EVENT_NAMES + DOMAIN_EVENT_NAMES)


def test_app_registers_two_applications_with_distinct_names() -> None:
    """US2 + US1: pv_measurement and pv_domain_events are separate Applications."""
    submitter = _RecordingSubmitter()
    app = PvMonitoringApp(submitter=submitter)
    names = sorted(a.application_name for a in app.applications())
    assert names == ["pv_domain_events", "pv_measurement"]


# --- US3: pv_measurement (15-min cycle) -----------------------------------


@pytest.mark.asyncio
async def test_measurement_events_buffered_until_flush() -> None:
    """US3-AC1+AC2: incoming measurement events are buffered, not submitted inline."""
    submitter = _RecordingSubmitter()
    app = PvMonitoringApp(submitter=submitter, report_interval_seconds=999.0)
    await app.on_event(_measurement_event("ActivePowerMeasured"))
    await app.on_event(_measurement_event("DailyEnergyYield", 5.0))
    assert submitter.calls == []  # not yet flushed


@pytest.mark.asyncio
async def test_measurement_flush_via_short_report_interval() -> None:
    """US3-AC2: flush triggers after report_interval and uses application_name=pv_measurement."""
    submitter = _RecordingSubmitter()
    app = PvMonitoringApp(submitter=submitter, report_interval_seconds=0.05)
    await app.start()
    try:
        await app.on_event(_measurement_event("ActivePowerMeasured", 12.5))
        await app.on_event(_measurement_event("DailyEnergyYield", 5.0))
        # Wait one cadence + a small grace.
        await asyncio.sleep(0.15)
    finally:
        await app.stop()

    measurement_calls = submitter.by_app("pv_measurement")
    assert measurement_calls, "no pv_measurement submit happened"
    # Both events landed in the same flush.
    assert any(len(batch) == 2 for batch in measurement_calls)


@pytest.mark.asyncio
async def test_stop_flushes_remaining_buffer() -> None:
    """Shutdown drains the buffer so no measurements are silently dropped."""
    submitter = _RecordingSubmitter()
    app = PvMonitoringApp(submitter=submitter, report_interval_seconds=999.0)
    await app.start()
    await app.on_event(_measurement_event("ActivePowerMeasured", 8.0))
    await app.stop()

    measurement_calls = submitter.by_app("pv_measurement")
    assert len(measurement_calls) == 1
    assert len(measurement_calls[0]) == 1


# --- US4: pv_domain_events (FLANK ≤ 1 s) ----------------------------------


@pytest.mark.asyncio
async def test_domain_event_submitted_within_one_second() -> None:
    """US4-AC1+AC2: DeviceStatusChanged + FaultDetected dispatch inline (no buffer)."""
    submitter = _RecordingSubmitter()
    app = PvMonitoringApp(submitter=submitter, report_interval_seconds=999.0)

    loop = asyncio.get_event_loop()
    t0 = loop.time()
    await app.on_event(_device_status_event())
    await app.on_event(_fault_event())
    elapsed = loop.time() - t0

    domain_calls = submitter.by_app("pv_domain_events")
    assert len(domain_calls) == 2
    assert domain_calls[0][0].event_name == "DeviceStatusChanged"
    assert domain_calls[1][0].event_name == "FaultDetected"
    # Inline dispatch — comfortably under the 1-second SLO.
    assert elapsed < 0.5


@pytest.mark.asyncio
async def test_routing_keeps_application_paths_disjoint() -> None:
    """US2-AC4 + US3 + US4: measurement events do not leak into domain submits."""
    submitter = _RecordingSubmitter()
    app = PvMonitoringApp(submitter=submitter, report_interval_seconds=0.05)
    await app.start()
    try:
        await app.on_event(_measurement_event("ActivePowerMeasured"))
        await app.on_event(_device_status_event())
        await asyncio.sleep(0.15)
    finally:
        await app.stop()

    measurement_payloads: list[EDMEvent] = [
        e for batch in submitter.by_app("pv_measurement") for e in batch
    ]
    domain_payloads: list[EDMEvent] = [
        e for batch in submitter.by_app("pv_domain_events") for e in batch
    ]

    assert all(isinstance(e, MeasurementEvent) for e in measurement_payloads)
    assert all(isinstance(e, (DeviceStatusChanged, FaultDetected)) for e in domain_payloads)


# --- US1-AC2 reproduced via PvMonitoringApp -------------------------------


@pytest.mark.asyncio
async def test_two_applications_drive_independent_submitter_calls() -> None:
    """US1-AC2/AC4 — two report identities lead to separate submit streams."""
    submitter = _RecordingSubmitter()
    app = PvMonitoringApp(submitter=submitter, report_interval_seconds=0.05)
    await app.start()
    try:
        for _ in range(2):
            await app.on_event(_device_status_event())
        await app.on_event(_measurement_event("ActivePowerMeasured"))
        await asyncio.sleep(0.15)
    finally:
        await app.stop()

    # Domain inline, measurement flushed separately — application_names disjoint.
    domain_count = len(submitter.by_app("pv_domain_events"))
    measurement_count = len(submitter.by_app("pv_measurement"))
    assert domain_count == 2
    assert measurement_count >= 1
    assert {name for name, _ in submitter.calls} == {
        "pv_domain_events",
        "pv_measurement",
    }


# --- ProtocolImplementation marker ----------------------------------------


def test_app_satisfies_report_submitter_protocol_assumption() -> None:
    """Smoke-check: the recording mock conforms to ReportSubmitter Protocol."""
    submitter: ReportSubmitter = _RecordingSubmitter()
    assert hasattr(submitter, "submit")
