"""bitshake_console Mini-App.

Spec reference: EE-07-F9-US1, EE-08-F6-US1.

`MiniApp` Protocol-Implementierung als `@dataclass`. Empfängt alle 7 bitShake
Event-Namen via `on_event()`, druckt sie formatiert auf stdout (Demo-Sichtbarkeit)
und reicht sie zusätzlich an einen optional injizierten ConnectorClient weiter
(EE-08-F6-US1).

Temporäre Test-Mini-App. Wird in EE-08 um Connector-Submit erweitert. Wird
durch echte UC Micro-Apps abgelöst.

Phase-Label-Verhalten: `Sample.phase` wird ausgegeben, wenn gesetzt; sonst `_`.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from typing import IO, ClassVar

from connector_client.client import ConnectorClient
from core.events import EDMEvent, EventSubscription

BITSHAKE_EVENT_NAMES: tuple[str, ...] = (
    "VoltageMeasured",
    "CurrentMeasured",
    "PhaseActivePowerMeasured",
    "PhaseAngleMeasured",
    "TotalActivePowerMeasured",
    "FrequencyMeasured",
    "CumulativeActiveEnergyRead",
)


def _all_subscriptions() -> list[EventSubscription]:
    return [EventSubscription(n) for n in BITSHAKE_EVENT_NAMES]


@dataclass
class BitShakeConsoleApp:
    """`MiniApp` Protocol — Walking-Skeleton-Endpunkt.

    Temporäre Test-Mini-App. Wird in EE-08 um Connector-Submit erweitert.
    Wird durch echte UC Micro-Apps abgelöst.
    """

    DEFAULT_NAME: ClassVar[str] = "bitshake_console"
    APPLICATION_NAME: ClassVar[str] = "bitshake_console"

    name: str = DEFAULT_NAME
    subscriptions: list[EventSubscription] = field(default_factory=_all_subscriptions)
    stream: IO[str] = field(default=sys.stdout)
    connector: ConnectorClient | None = None

    async def on_event(self, event: EDMEvent) -> None:
        sample_summary = "  ".join(
            f"{s.phase or '_'}={s.value:g}{s.unit or ''}" for s in event.samples
        )
        line = (
            f"[{event.received_at.isoformat(timespec='milliseconds')}] "
            f"{event.event_name:<32}  {sample_summary}"
        )
        if event.static_fields:
            line += f"  static={event.static_fields}"
        print(line, file=self.stream, flush=True)

        if self.connector is not None:
            await self.connector.submit(
                application_name=self.APPLICATION_NAME,
                events=[event],
            )
