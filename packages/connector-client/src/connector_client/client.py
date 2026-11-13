"""ConnectorClient — Public API für Mini-Apps (EE-08-F5-US1).

Übernimmt Lifecycle, Reset-State, Lazy-Assembler-Verwaltung und User-Properties-Builder.
Mini-Apps rufen ausschließlich `submit(application_name, events)`.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from core.models.measurement import MeasurementEvent

from connector_client.assembly import ReportAssembler
from connector_client.config import ConnectorConfig
from connector_client.transport import IoTCoreTransport

# K3 3B §6 TTL-Tabelle: adapter_report TTL = 120s
_ADAPTER_REPORT_TTL_SECONDS = 120
_MESSAGE_TYPE_ADAPTER_REPORT = "adapter_report"
_CONTENT_TYPE_PROTOBUF = "application/protobuf"


class ConnectorClient:
    def __init__(
        self,
        config: ConnectorConfig,
        transport: IoTCoreTransport,
    ) -> None:
        self._config = config
        self._transport = transport
        self._reset_session_id = str(uuid.uuid4())
        self._first_report_emitted = False
        self._assemblers: dict[str, ReportAssembler] = {}
        self._topic = config.render_topic()

    @property
    def reset_session_id(self) -> str:
        return self._reset_session_id

    async def start(self) -> None:
        await self._transport.start()

    async def stop(self) -> None:
        await self._transport.stop()

    def _get_or_create_assembler(self, application_name: str) -> ReportAssembler:
        assembler = self._assemblers.get(application_name)
        if assembler is None:
            assembler = ReportAssembler(
                application_name=application_name,
                connector_id=self._config.edm.connector_id,
                reset_session_id=self._reset_session_id,
            )
            self._assemblers[application_name] = assembler
        return assembler

    def _build_user_properties(
        self,
        application_name: str,
        dispatch_timestamp: datetime,
    ) -> dict[str, str]:
        valid_until = dispatch_timestamp.timestamp() + _ADAPTER_REPORT_TTL_SECONDS
        return {
            "tenant_id": self._config.edm.tenant_id,
            "connector_id": self._config.edm.connector_id,
            "application_name": application_name,
            "dispatch_timestamp": str(int(dispatch_timestamp.timestamp())),
            "valid_until": str(int(valid_until)),
            "message_type": _MESSAGE_TYPE_ADAPTER_REPORT,
            "message_id": str(uuid.uuid4()),
            "content_type": _CONTENT_TYPE_PROTOBUF,
        }

    async def submit(
        self,
        application_name: str,
        events: list[MeasurementEvent],
    ) -> None:
        assembler = self._get_or_create_assembler(application_name)
        first_report = not self._first_report_emitted
        report = assembler.assemble(events, first_report=first_report)
        self._first_report_emitted = True

        payload = report.SerializeToString()
        properties = self._build_user_properties(
            application_name=application_name,
            dispatch_timestamp=datetime.now(UTC),
        )
        await self._transport.publish(
            topic=self._topic,
            payload=payload,
            properties=properties,
        )
