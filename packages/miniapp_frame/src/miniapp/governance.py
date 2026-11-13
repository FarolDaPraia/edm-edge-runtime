# miniapp_frame/src/miniapp/governance.py

"""app.yaml Governance — Schema-Validierung + Uniqueness.

Spec reference: EE-03-F4 app.yaml Governance & Validierung, EE-03-F5
Schema-Bereinigung.

AC:
- Schema: app.{name, version, type}, subscriptions[], commands, report.application_name
- EE-03-F5: `flush_interval_seconds` und `default_cause_of_submit` rejected
- Laden beim Start; ungültiges Schema → Start schlägt fehl
- Doppelter application_name → Start-Fehler
"""

from __future__ import annotations

from pathlib import Path

import yaml
from core.models import AppManifest


def load_manifest(path: Path) -> AppManifest:
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return AppManifest.model_validate(data)


def validate_unique_application_names(manifests: list[AppManifest]) -> None:
    names = [m.report.application_name for m in manifests]
    if len(names) != len(set(names)):
        raise ValueError("Duplicate application_name in manifests")
