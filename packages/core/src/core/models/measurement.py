# core/src/core/models/measurement.py

"""Measurement Event + Sample.

Referenz: K3 3D-1 EDMEvent, EDMCommand, CommandDirection (v2-Patch 2026-05-01).

`MeasurementEvent` ist der zentrale Output des Adapter Behavior Layers (EE-07-F7).
`atomic_snapshot`-Strategy: alle `samples[]` einer Source-Nachricht teilen
`received_at`.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class Sample(BaseModel):
    model_config = ConfigDict(frozen=True)

    value: float
    unit: str | None = None
    phase: str | None = None
    timestamp: datetime
    extras: dict[str, str] = Field(default_factory=dict)


class MeasurementEvent(BaseModel):
    model_config = ConfigDict(frozen=True)

    event_name: str
    samples: list[Sample]
    received_at: datetime
    source_adapter_id: str
    static_fields: dict[str, str] = Field(default_factory=dict)
