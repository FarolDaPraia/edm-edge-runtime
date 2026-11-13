"""EE-08-F1-US3 — Roundtrip-Test für AdapterReport.

Verifiziert: Protobuf-Object → SerializeToString → FromString → Deep-Equal.
"""

from __future__ import annotations

from connector_client.proto import AdapterReport, EDMEvent, Sample
from google.protobuf.timestamp_pb2 import Timestamp


def _ts(seconds: int, nanos: int = 0) -> Timestamp:
    t = Timestamp()
    t.seconds = seconds
    t.nanos = nanos
    return t


def test_adapter_report_roundtrip() -> None:
    sample_a = Sample(value=230.5, unit="V", phase="L1", extras={"src": "mt631"})
    sample_a.timestamp.CopyFrom(_ts(1735689600))
    sample_b = Sample(value=12.34, unit="A", extras={})

    event = EDMEvent(
        event_name="GridVoltage",
        source_adapter_id="bitshake_wob_01",
        samples=[sample_a, sample_b],
        static_fields={"site": "demo-site", "phase_count": "3"},
    )
    event.received_at.CopyFrom(_ts(1735689600, 500_000_000))

    report = AdapterReport(
        connector_id="edm_demo_01",
        application_name="bitshake_console",
        sequence_number=1,
        sequence_reset=True,
        reset_session_id="11111111-2222-3333-4444-555555555555",
        connector_version="0.1.0",
        events=[event],
    )
    report.create_datetime.CopyFrom(_ts(1735689601))

    bytes_out = report.SerializeToString()
    assert bytes_out, "SerializeToString muss non-empty bytes liefern"

    decoded = AdapterReport()
    decoded.ParseFromString(bytes_out)

    assert decoded == report, "Deep-Equal Roundtrip muss identisch sein"
    assert decoded.events[0].samples[0].phase == "L1"
    assert decoded.events[0].static_fields["site"] == "demo-site"
