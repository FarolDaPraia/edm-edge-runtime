"""ReportAssembler — pro App, K3 3B §3.1 Header + Pydantic→Protobuf Mapping.

EE-08-F3-US1: Konstruktor + Header + Mapping.
EE-08-F3-US2 ergänzt sequence_number-Logik und das first_report-Argument.
"""

from __future__ import annotations

from importlib.metadata import version

from core.models.measurement import MeasurementEvent, Sample
from core.utils.time_utils import utc_now
from google.protobuf.timestamp_pb2 import Timestamp

from connector_client.proto import AdapterReport
from connector_client.proto import EDMEvent as ProtoEDMEvent
from connector_client.proto import Sample as ProtoSample


def _to_timestamp(dt) -> Timestamp:
    ts = Timestamp()
    ts.FromDatetime(dt)
    return ts


def _map_sample(sample: Sample) -> ProtoSample:
    proto = ProtoSample(
        value=sample.value,
        unit=sample.unit or "",
        extras=dict(sample.extras),
    )
    if sample.phase is not None:
        proto.phase = sample.phase
    proto.timestamp.CopyFrom(_to_timestamp(sample.timestamp))
    return proto


def _map_event(event: MeasurementEvent) -> ProtoEDMEvent:
    proto = ProtoEDMEvent(
        event_name=event.event_name,
        source_adapter_id=event.source_adapter_id,
        samples=[_map_sample(s) for s in event.samples],
        static_fields=dict(event.static_fields),
    )
    proto.received_at.CopyFrom(_to_timestamp(event.received_at))
    return proto


class ReportAssembler:
    def __init__(
        self,
        application_name: str,
        connector_id: str,
        reset_session_id: str,
    ) -> None:
        self._application_name = application_name
        self._connector_id = connector_id
        self._reset_session_id = reset_session_id
        self._connector_version = version("connector-client")
        self._sequence_number = 0

    @property
    def reset_session_id(self) -> str:
        return self._reset_session_id

    def assemble(
        self,
        events: list[MeasurementEvent],
        first_report: bool = False,
    ) -> AdapterReport:
        self._sequence_number += 1
        report = AdapterReport(
            connector_id=self._connector_id,
            application_name=self._application_name,
            sequence_number=self._sequence_number,
            sequence_reset=first_report,
            reset_session_id=self._reset_session_id,
            connector_version=self._connector_version,
            events=[_map_event(e) for e in events],
        )
        report.create_datetime.CopyFrom(_to_timestamp(utc_now()))
        return report
