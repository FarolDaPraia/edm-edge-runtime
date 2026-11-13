# core/src/core/models/manifest.py

"""app.yaml Manifest Schema.

Spec reference: EE-03-F4 app.yaml Governance, EE-03-F5 Schema-Bereinigung.

EE-03-F5: `flush_interval_seconds` und `default_cause_of_submit` sind obsolet.
Der Validator wirft bei Vorhandensein einen klaren Fehler — Timer-Logik ist
app-intern, Submit-Differenzierung läuft über `message_type` in MQTT User
Properties (EE-04-F2-US5).
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

_OBSOLETE_FIELDS_REPORT = ("flush_interval_seconds", "default_cause_of_submit")
_OBSOLETE_MSG = "Feld {field} obsolet seit EE-03-F5 — Timer-Logik ist app-intern."


class AppSubscription(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_name: str
    field: str | None = None


class AppReportConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    application_name: str

    @model_validator(mode="before")
    @classmethod
    def _reject_obsolete_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for field in _OBSOLETE_FIELDS_REPORT:
                if field in data:
                    raise ValueError(_OBSOLETE_MSG.format(field=f"`report.{field}`"))
        return data


class AppCoreConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    version: str
    type: str  # mini_app | micro_app | hardware_adapter


class AppManifest(BaseModel):
    """Schema für `app.yaml` pro Mini-App / UC Micro-App / HW-Adapter.

    Top-Level mappt auf YAML-Struktur: `app:`, `report:`, `subscriptions:`,
    `commands:`. Das verschachtelte `app:` wird in `AppCoreConfig` validiert.
    """

    model_config = ConfigDict(extra="forbid")

    app: AppCoreConfig
    subscriptions: list[AppSubscription] = Field(default_factory=list)
    commands: bool = False
    report: AppReportConfig
