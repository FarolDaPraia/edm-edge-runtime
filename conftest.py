"""Pytest project-level conftest.

EE-08-F9-US2: Tests marked `@pytest.mark.live_aws` are skipped by default
(they need MT631 hardware + AWS IoT credentials). The user opts in via
`pytest -m live_aws ...` — this hook short-circuits the skip when the user
explicitly selects the marker.

Also auto-loads `.env` from the repo root into `os.environ` so that
${AWS_IOT_*} placeholders in connector.yaml resolve when the smoke test
forks apps_edge.main.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(REPO_ROOT / ".env")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    selected_marker_expr = config.getoption("-m") or ""
    if "live_aws" in selected_marker_expr:
        return

    skip_live = pytest.mark.skip(
        reason="live_aws default-skipped; run `pytest -m live_aws` to opt in"
    )
    for item in items:
        if "live_aws" in item.keywords:
            item.add_marker(skip_live)
