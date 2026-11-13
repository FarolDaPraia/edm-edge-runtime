"""EE-08-F3-US1 — ReportAssembler Konstruktor + Header + Mapping."""

from __future__ import annotations

from datetime import UTC, datetime

from connector_client.assembly import ReportAssembler
from core.models.measurement import MeasurementEvent, Sample


def _event() -> MeasurementEvent:
    return MeasurementEvent(
        event_name="GridVoltage",
        samples=[
            Sample(
                value=230.5,
                unit="V",
                phase="L1",
                timestamp=datetime(2026, 5, 1, 12, 0, 0, tzinfo=UTC),
                extras={"src": "mt631"},
            ),
            Sample(
                value=12.34,
                unit="A",
                timestamp=datetime(2026, 5, 1, 12, 0, 0, 500_000, tzinfo=UTC),
            ),
        ],
        received_at=datetime(2026, 5, 1, 12, 0, 0, tzinfo=UTC),
        source_adapter_id="bitshake_wob_01",
        static_fields={"site": "demo-site"},
    )


def test_header_fields_set_from_constructor() -> None:
    assembler = ReportAssembler(
        application_name="bitshake_console",
        connector_id="edm_demo_01",
        reset_session_id="11111111-2222-3333-4444-555555555555",
    )
    report = assembler.assemble(events=[_event()])

    assert report.application_name == "bitshake_console"
    assert report.connector_id == "edm_demo_01"
    assert report.reset_session_id == "11111111-2222-3333-4444-555555555555"
    assert report.connector_version == "0.1.0"
    assert report.create_datetime.seconds > 0


def test_event_mapping_pydantic_to_protobuf() -> None:
    assembler = ReportAssembler("app", "conn", "session")
    report = assembler.assemble(events=[_event()])

    assert len(report.events) == 1
    proto_event = report.events[0]
    assert proto_event.event_name == "GridVoltage"
    assert proto_event.source_adapter_id == "bitshake_wob_01"
    assert proto_event.static_fields == {"site": "demo-site"}
    assert len(proto_event.samples) == 2

    s1 = proto_event.samples[0]
    assert s1.value == 230.5
    assert s1.unit == "V"
    assert s1.phase == "L1"
    assert s1.extras == {"src": "mt631"}
    assert s1.timestamp.seconds > 0

    s2 = proto_event.samples[1]
    assert s2.value == 12.34
    assert s2.unit == "A"
    # phase optional → not set
    assert s2.HasField("phase") is False


def test_sequence_number_monotonic_per_instance() -> None:
    """F3-US2 AC5: 3 Reports nacheinander → sequence_number = 1, 2, 3."""
    assembler = ReportAssembler("app", "conn", "session")
    events = [_event()]
    r1 = assembler.assemble(events, first_report=True)
    r2 = assembler.assemble(events)
    r3 = assembler.assemble(events)
    assert (r1.sequence_number, r2.sequence_number, r3.sequence_number) == (1, 2, 3)


def test_first_report_flag_drives_sequence_reset() -> None:
    """F3-US2 AC2/AC6: sequence_reset == first_report; AC3: counter not reset."""
    assembler = ReportAssembler("app", "conn", "session")
    events = [_event()]
    r1 = assembler.assemble(events, first_report=True)
    r2 = assembler.assemble(events, first_report=False)
    assert r1.sequence_reset is True
    assert r2.sequence_reset is False
    assert r1.sequence_number == 1
    assert r2.sequence_number == 2


def test_two_assemblers_count_independently() -> None:
    """F3-US2 AC7: 2 Instanzen zählen pro App unabhängig."""
    a1 = ReportAssembler("app_one", "conn", "session")
    a2 = ReportAssembler("app_two", "conn", "session")
    events = [_event()]
    seq_a1 = [a1.assemble(events).sequence_number for _ in range(3)]
    seq_a2 = [a2.assemble(events).sequence_number for _ in range(3)]
    assert seq_a1 == [1, 2, 3]
    assert seq_a2 == [1, 2, 3]


def test_reset_session_id_readonly() -> None:
    """F3-US2 AC4: reset_session_id im Konstruktor gesetzt + read-only Zugriff."""
    assembler = ReportAssembler("app", "conn", "stable-session-id")
    assert assembler.reset_session_id == "stable-session-id"
