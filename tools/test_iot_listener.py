"""EE-08-F7-US2/US3 — validator + sequence tracker unit tests."""

from __future__ import annotations

from connector_client.proto import AdapterReport, EDMEvent, Sample
from google.protobuf.timestamp_pb2 import Timestamp

from tools.iot_listener import (
    SequenceTracker,
    validate_report,
    validate_user_properties,
)


def _ts(seconds: int = 1735689600) -> Timestamp:
    t = Timestamp()
    t.seconds = seconds
    return t


def _valid_report(
    connector_id: str = "edm_demo_01",
    application_name: str = "bitshake_console",
    sequence_number: int = 1,
    reset_session_id: str = "session-uuid",
) -> AdapterReport:
    sample = Sample(value=230.0, unit="V")
    sample.timestamp.CopyFrom(_ts())
    event = EDMEvent(
        event_name="VoltageMeasured",
        source_adapter_id="bitshake_wob_01",
        samples=[sample],
    )
    event.received_at.CopyFrom(_ts())
    report = AdapterReport(
        connector_id=connector_id,
        application_name=application_name,
        sequence_number=sequence_number,
        sequence_reset=(sequence_number == 1),
        reset_session_id=reset_session_id,
        connector_version="0.1.0",
        events=[event],
    )
    report.create_datetime.CopyFrom(_ts())
    return report


def _valid_props(report: AdapterReport) -> dict[str, str]:
    return {
        "tenant_id": "demo",
        "connector_id": report.connector_id,
        "application_name": report.application_name,
        "dispatch_timestamp": "1735689600",
        "valid_until": "1735689720",
        "message_type": "adapter_report",
        "message_id": "abc-123",
        "content_type": "application/protobuf",
    }


def test_validate_report_ok_for_full_report() -> None:
    report = _valid_report()
    assert validate_report(report) == []


def test_validate_report_flags_missing_create_datetime() -> None:
    report = _valid_report()
    report.ClearField("create_datetime")
    errors = validate_report(report)
    assert any("create_datetime" in e for e in errors)


def test_validate_report_flags_empty_event_samples() -> None:
    report = _valid_report()
    report.events[0].ClearField("samples")
    errors = validate_report(report)
    assert any("samples empty" in e for e in errors)


def test_validate_user_properties_ok() -> None:
    report = _valid_report()
    assert validate_user_properties(_valid_props(report), report) == []


def test_validate_user_properties_flags_missing_keys() -> None:
    report = _valid_report()
    props = _valid_props(report)
    del props["tenant_id"]
    errors = validate_user_properties(props, report)
    assert any("tenant_id missing" in e for e in errors)


def test_validate_user_properties_flags_application_name_mismatch() -> None:
    report = _valid_report(application_name="bitshake_console")
    props = _valid_props(report)
    props["application_name"] = "other_app"
    errors = validate_user_properties(props, report)
    assert any("application_name mismatch" in e for e in errors)


def test_sequence_tracker_ok_on_monotonic_increment() -> None:
    tracker = SequenceTracker()
    assert tracker.update("app", 1, "session-A") == []
    assert tracker.update("app", 2, "session-A") == []
    assert tracker.update("app", 3, "session-A") == []


def test_sequence_tracker_emits_gap_on_skip() -> None:
    tracker = SequenceTracker()
    tracker.update("app", 1, "session-A")
    out = tracker.update("app", 5, "session-A")
    assert any(rec["status"] == "GAP" and rec["app"] == "app" for rec in out)


def test_sequence_tracker_emits_reorder_on_lower_seq() -> None:
    tracker = SequenceTracker()
    tracker.update("app", 5, "session-A")
    out = tracker.update("app", 3, "session-A")
    assert any(rec["status"] == "REORDER" for rec in out)


def test_sequence_tracker_emits_session_event_on_new_uuid() -> None:
    tracker = SequenceTracker()
    tracker.update("app", 1, "session-A")
    out = tracker.update("app", 1, "session-B")
    assert any(rec["status"] == "SESSION" for rec in out)


def test_sequence_tracker_per_app_independent_counting() -> None:
    tracker = SequenceTracker()
    assert tracker.update("app1", 1, "session-A") == []
    assert tracker.update("app2", 1, "session-A") == []
    assert tracker.update("app1", 2, "session-A") == []
    assert tracker.update("app2", 2, "session-A") == []
