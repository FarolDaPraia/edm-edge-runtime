"""Command-Topic Subscription + Dispatch.

Spec reference: EE-04-F4 Command-Topic Subscription & Dispatch.

AC:
- AC1: Subscribe auf `edm/<connectorId>/commands`
- AC2: Schema-Validierung
- AC3: `valid_until` Prüfung
- AC4: Unbekannte App → verworfen + Monitoring-Event
- AC5: Dispatch an `AppRegistry.dispatch_command()`
"""

from __future__ import annotations


class CommandSubscriber:
    def __init__(self) -> None:
        raise NotImplementedError  # EE-04-F4-US1..US3
