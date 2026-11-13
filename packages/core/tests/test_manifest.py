"""Tests für `AppManifest` Schema (EE-03-F4) inkl. EE-03-F5 Korrekturen."""

from __future__ import annotations

import pytest
from core.models import AppManifest
from pydantic import ValidationError


def _valid_manifest_dict() -> dict[str, object]:
    return {
        "app": {"name": "test-app", "version": "0.1.0", "type": "mini_app"},
        "subscriptions": [],
        "commands": False,
        "report": {"application_name": "test_app"},
    }


def test_valid_manifest_accepted() -> None:
    m = AppManifest.model_validate(_valid_manifest_dict())
    assert m.app.name == "test-app"
    assert m.report.application_name == "test_app"


def test_flush_interval_seconds_rejected() -> None:
    """EE-03-F5 AC1: `flush_interval_seconds` löst klaren Fehler aus."""
    data = _valid_manifest_dict()
    data["report"]["flush_interval_seconds"] = 60  # type: ignore[index]
    with pytest.raises(ValidationError) as exc:
        AppManifest.model_validate(data)
    assert "flush_interval_seconds" in str(exc.value)
    assert "EE-03-F5" in str(exc.value)


def test_default_cause_of_submit_rejected() -> None:
    """EE-03-F5 AC1: `default_cause_of_submit` löst klaren Fehler aus."""
    data = _valid_manifest_dict()
    data["report"]["default_cause_of_submit"] = "time"  # type: ignore[index]
    with pytest.raises(ValidationError) as exc:
        AppManifest.model_validate(data)
    assert "default_cause_of_submit" in str(exc.value)
    assert "EE-03-F5" in str(exc.value)


def test_unknown_top_level_field_rejected() -> None:
    data = _valid_manifest_dict()
    data["runtime"] = {"hot_reload": True}
    with pytest.raises(ValidationError):
        AppManifest.model_validate(data)


def test_subscriptions_list_validates_event_name() -> None:
    data = _valid_manifest_dict()
    data["subscriptions"] = [{"event_name": "VoltageMeasured", "field": "voltageL1"}]
    m = AppManifest.model_validate(data)
    assert m.subscriptions[0].event_name == "VoltageMeasured"
    assert m.subscriptions[0].field == "voltageL1"


def test_in_tree_app_yamls_load() -> None:
    """EE-03-F5-US3 AC4 (verifizierbarer Teil): alle in-tree app.yaml Files
    parsen sauber gegen das neue Schema."""
    import pathlib

    import yaml

    repo_root = pathlib.Path(__file__).resolve().parents[3]
    paths = [
        repo_root / "hw_adapters" / "bitShake" / "app.yaml",
        repo_root / "miniapps" / "raw-recorder" / "app.yaml",
        repo_root / "miniapps" / "on-demand-upload" / "app.yaml",
    ]
    for p in paths:
        assert p.exists(), f"app.yaml fehlt: {p}"
        with p.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        AppManifest.model_validate(data)
