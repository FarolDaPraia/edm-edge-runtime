# core/src/core/models/events.py

"""Command- und Monitoring-Event Modelle.

Spec reference: EE-03-F3 Command Dispatch, EE-04-F4 Command Topic.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel


class AppCommand(BaseModel):
    command_id: UUID
    issued_at: datetime
    valid_until: datetime
    target_app: str
    command_type: str
    payload: dict[str, Any] = {}


class CommandResult(BaseModel):
    command_id: UUID
    status: str  # accepted | rejected | executed | failed
    message: str | None = None


class MonitoringEvent(BaseModel):
    event_name: str
    detected_at: datetime
    payload: dict[str, Any] = {}
