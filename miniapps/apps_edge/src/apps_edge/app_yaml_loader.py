# miniapps/apps_edge/src/apps_edge/app_yaml_loader.py

"""Lädt alle `app.yaml` beim Start (siehe EE-03-F4-US2)."""

from __future__ import annotations

from pathlib import Path

from core.models import AppManifest
from miniapp.governance import load_manifest, validate_unique_application_names


def load_all_manifests(config_dir: Path) -> list[AppManifest]:
    manifests = [load_manifest(p) for p in config_dir.glob("*/app.yaml")]
    validate_unique_application_names(manifests)
    return manifests
