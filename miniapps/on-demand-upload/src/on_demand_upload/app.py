"""On-Demand Upload Mini-App.

Spec reference: EE-01-F4 On-Demand Upload Mini-App.

AC:
- AC1: Abonniert Command-Topic via Connector Client
- AC2: Liest nur `.ok`-markierte Chunks
- AC3: Sendet Chunks via `submit_report()` an Connector Client
- AC4: Command-Quittierung
- AC5: Abgelaufener Command wird verworfen + geloggt
"""

from __future__ import annotations

from core.events import EDMEvent
from core.models import AppCommand, CommandResult
from miniapp import MiniApp


class OnDemandUploadApp(MiniApp):
    APPLICATION_NAME = "raw_data_upload"

    async def on_event(self, event: EDMEvent) -> None:
        return None  # App abonniert keine Events — nur Commands

    async def on_command(self, command: AppCommand) -> CommandResult:
        raise NotImplementedError  # EE-01-F4-US1..US3
