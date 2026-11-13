"""PV monitoring MiniApp (EE-10-F4-US2/US3/US4).

Eine MiniApp, zwei Report-Identitäten:

- ``pv_measurement`` puffert ``ActivePowerMeasured``, ``DailyEnergyYield``,
  ``TotalEnergyYield`` und flushed periodisch (default 900 s, K3-konform).
  Eigene ``sequence_number`` im ConnectorClient via ``application_name``.
- ``pv_domain_events`` submitted ``DeviceStatusChanged`` und ``FaultDetected``
  unmittelbar (Latenz ≤ 1 s) bei Empfang — kein Batching.

Logging-Channel ``connector_client`` ist die Quelle für ``missing_manifest_id``
und ``router_error`` — Smoke-Test gegen diese (siehe US5-AC5).
"""

from __future__ import annotations

import asyncio
import logging
from typing import ClassVar

from core.events import EDMEvent, EventSubscription
from core.models.measurement import MeasurementEvent
from miniapp import MiniApp, ReportSubmitter

logger = logging.getLogger(__name__)

MEASUREMENT_EVENT_NAMES: tuple[str, ...] = (
    "ActivePowerMeasured",
    "DailyEnergyYield",
    "TotalEnergyYield",
)
DOMAIN_EVENT_NAMES: tuple[str, ...] = (
    "DeviceStatusChanged",
    "FaultDetected",
)
_ALL_SUBSCRIPTIONS: tuple[str, ...] = MEASUREMENT_EVENT_NAMES + DOMAIN_EVENT_NAMES

DEFAULT_REPORT_INTERVAL_SECONDS = 900.0  # 15 minutes — K3 §4.3 cadence


class PvMonitoringApp(MiniApp):
    """SUN2000 PV monitoring use-case MiniApp.

    Wires up two ``Application`` slots (``pv_measurement`` + ``pv_domain_events``)
    against the ConnectorClient submitter. ``on_event()`` routes events by
    name; the measurement application buffers + flushes; the domain-events
    application submits inline.
    """

    APPLICATION_NAME: ClassVar[str] = "pv_monitoring"

    MEASUREMENT_APPLICATION_NAME: ClassVar[str] = "pv_measurement"
    DOMAIN_EVENTS_APPLICATION_NAME: ClassVar[str] = "pv_domain_events"

    def __init__(
        self,
        submitter: ReportSubmitter,
        *,
        report_interval_seconds: float = DEFAULT_REPORT_INTERVAL_SECONDS,
    ) -> None:
        super().__init__()
        self._submitter = submitter
        self._report_interval = report_interval_seconds
        self._measurement = self.register_application(self.MEASUREMENT_APPLICATION_NAME, submitter)
        self._domain_events = self.register_application(
            self.DOMAIN_EVENTS_APPLICATION_NAME, submitter
        )
        self._measurement_buffer: list[MeasurementEvent] = []
        self._buffer_lock = asyncio.Lock()
        self._flush_task: asyncio.Task[None] | None = None

    @property
    def subscriptions(self) -> list[EventSubscription]:
        return [EventSubscription(n) for n in _ALL_SUBSCRIPTIONS]

    async def start(self) -> None:
        """Spawn the periodic flush task for the measurement application."""
        if self._flush_task is not None:
            raise RuntimeError("PvMonitoringApp already started")
        self._flush_task = asyncio.create_task(self._flush_loop())

    async def stop(self) -> None:
        if self._flush_task is None:
            return
        self._flush_task.cancel()
        try:
            await self._flush_task
        except asyncio.CancelledError:
            pass
        self._flush_task = None
        # Flush remaining buffered measurements on shutdown so we don't drop
        # the last partial window.
        await self._flush_measurements()

    async def on_event(self, event: EDMEvent) -> None:
        """Route incoming events to the measurement buffer or domain submit.

        US2-AC4: Single ``on_event`` dispatches by ``event_name`` to the
        responsible Application. Unknown names are dropped (defensive — the
        EventBus filters by subscription, but the runtime guard keeps a stray
        event from breaking either path).
        """
        name = event.event_name
        if name in MEASUREMENT_EVENT_NAMES:
            if not isinstance(event, MeasurementEvent):
                logger.warning(
                    "Dropping non-MeasurementEvent on measurement path",
                    extra={"event_name": name},
                )
                return
            await self._buffer_measurement(event)
        elif name in DOMAIN_EVENT_NAMES:
            # US4-AC1+AC2: submit immediately (≤ 1 s).
            await self._domain_events.submit_events([event])
        else:
            logger.debug("Unhandled event name in pv_monitoring", extra={"event_name": name})

    async def _buffer_measurement(self, event: MeasurementEvent) -> None:
        async with self._buffer_lock:
            self._measurement_buffer.append(event)

    async def _flush_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(self._report_interval)
                await self._flush_measurements()
        except asyncio.CancelledError:
            raise

    async def _flush_measurements(self) -> None:
        async with self._buffer_lock:
            pending = self._measurement_buffer
            self._measurement_buffer = []
        await self._measurement.submit_events(pending)
