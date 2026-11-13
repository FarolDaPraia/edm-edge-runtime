"""Drift Detection.

Spec reference: EE-02-F5 Drift Detection & Monitoring.

AC:
- AC1: Drift = `received_at` minus Hardware-Timestamp
- AC2: Schwellwert via `monitoring.drift_threshold_seconds` (Default 60)
- AC3: `Monitoring.AdapterDriftDetected` Event
- AC4: Kein Hardware-Timestamp → kein Drift-Check
"""

from __future__ import annotations

from datetime import datetime


class DriftDetector:
    DEFAULT_THRESHOLD_SECONDS = 60

    def __init__(self, threshold_seconds: int = DEFAULT_THRESHOLD_SECONDS) -> None:
        self._threshold = threshold_seconds

    def check(
        self,
        signal_name: str,
        hardware_ts: datetime | None,
        received_at: datetime,
    ) -> float | None:
        if hardware_ts is None:
            return None
        drift = (received_at - hardware_ts).total_seconds()
        return drift if drift > self._threshold else None
