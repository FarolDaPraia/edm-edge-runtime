from datetime import datetime, timedelta

from adapter.monitoring import DriftDetector


def test_drift_below_threshold_returns_none() -> None:
    detector = DriftDetector(threshold_seconds=60)
    now = datetime.fromtimestamp(1000)
    assert detector.check("signal", now - timedelta(seconds=30), now) is None


def test_drift_above_threshold_returns_drift() -> None:
    detector = DriftDetector(threshold_seconds=60)
    now = datetime.fromtimestamp(1000)
    drift = detector.check("signal", now - timedelta(seconds=120), now)
    assert drift == 120


def test_drift_no_hardware_timestamp_returns_none() -> None:
    detector = DriftDetector(threshold_seconds=60)
    assert detector.check("signal", None, datetime.fromtimestamp(1000)) is None
