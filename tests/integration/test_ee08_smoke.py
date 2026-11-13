"""EE-08-F9-US2 — End-to-end smoke test against MT631 + AWS IoT Core.

Marked @pytest.mark.live_aws — skipped by default. Run manually with:

    pytest -m live_aws tests/integration/test_ee08_smoke.py -v

Requirements:
    * MT631 powered + LAN-reachable, env-File sourced (AWS_IOT_*).
    * /etc/edm/connector.yaml or `--connector-config <path>` set.
    * F7-Validator-Tool's AWS IoT subscribe policy granted to the cert.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


@pytest.mark.live_aws
def test_ee08_e2e_smoke(tmp_path: Path) -> None:
    """AC6 (happy path, no reconnect): ≥50 OK, zero FAIL/GAP/REORDER."""
    duration = 60
    bitshake_config = REPO / "hw_adapters" / "bitShake" / "config.yaml"
    connector_config = Path(
        os.environ.get(
            "CONNECTOR_CONFIG", REPO / "miniapps" / "apps_edge" / "config" / "connector.yaml"
        )
    )
    assert bitshake_config.exists(), bitshake_config
    assert connector_config.exists(), connector_config

    listener_log = tmp_path / "listener.jsonl"

    edge = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "apps_edge.main",
            "--config",
            str(bitshake_config),
            "--connector-config",
            str(connector_config),
            "--duration",
            str(duration),
        ],
        cwd=REPO,
        env=os.environ.copy(),
    )
    listener = subprocess.Popen(
        [sys.executable, "-m", "tools.iot_listener"],
        cwd=REPO,
        stdout=listener_log.open("wb"),
        stderr=subprocess.STDOUT,
        env=os.environ.copy(),
    )

    try:
        edge.wait(timeout=duration + 30)
    finally:
        time.sleep(2)  # give listener a moment to drain in-flight reports
        listener.terminate()
        try:
            listener.wait(timeout=5)
        except subprocess.TimeoutExpired:
            listener.kill()

    assert edge.returncode == 0, f"edge process exit={edge.returncode}"

    records = []
    for line in listener_log.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue

    statuses = [r.get("status") for r in records]
    ok_count = statuses.count("OK")
    fails = [r for r in records if r.get("status") == "FAIL"]
    gaps = [r for r in records if r.get("status") == "GAP"]
    reorders = [r for r in records if r.get("status") == "REORDER"]

    assert ok_count >= 50, f"expected ≥50 OK reports, got {ok_count}: {statuses[:20]}"
    assert not fails, f"FAILs: {fails}"
    assert not gaps, f"GAPs: {gaps}"
    assert not reorders, f"REORDERs: {reorders}"
