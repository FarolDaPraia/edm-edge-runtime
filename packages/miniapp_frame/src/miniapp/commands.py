# miniapp_frame/src/miniapp/commands.py

"""Command Dispatch pro App.

Spec reference: EE-03-F3 Command-Empfang & Dispatch.

AC:
- AC1: Dispatch anhand `target_app`
- AC2: Apps ohne `on_command()` werden nicht registriert
- AC3: `valid_until` Prüfung vor Dispatch
- AC4: Unbekannte App → Monitoring-Event
- AC5: `CommandResult` via `submit_report()`
"""

from __future__ import annotations


class CommandDispatcher:
    def __init__(self) -> None:
        raise NotImplementedError  # EE-03-F3-US1..US3
