"""EE-08-F5-US1/US2 — ConnectorClient + submit() + Lazy-Assembler + Reset-State."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from connector_client.client import ConnectorClient
from connector_client.config import (
    CloudSection,
    ConnectorConfig,
    EdmSection,
    TlsSection,
)
from connector_client.proto import AdapterReport
from core.models.measurement import MeasurementEvent, Sample


def _config() -> ConnectorConfig:
    return ConnectorConfig(
        edm=EdmSection(connector_id="edm_demo_01", tenant_id="demo"),
        cloud=CloudSection(
            endpoint="iot.example.com",
            port=8883,
            topic_template="edm/{connector_id}/reports",
            tls=TlsSection(
                ca=Path("/tmp/ca.pem"),
                cert=Path("/tmp/cert.pem"),
                key=Path("/tmp/key.pem"),
            ),
        ),
    )


def _event(name: str = "GridVoltage") -> MeasurementEvent:
    return MeasurementEvent(
        event_name=name,
        samples=[Sample(value=230.5, unit="V", timestamp=datetime(2026, 5, 1, 12, tzinfo=UTC))],
        received_at=datetime(2026, 5, 1, 12, tzinfo=UTC),
        source_adapter_id="bitshake_wob_01",
        static_fields={},
    )


@pytest.mark.asyncio
async def test_submit_publishes_to_rendered_topic_with_properties() -> None:
    transport = AsyncMock()
    client = ConnectorClient(config=_config(), transport=transport)

    await client.submit("bitshake_console", [_event()])

    assert transport.publish.await_count == 1
    kwargs = transport.publish.call_args.kwargs
    assert kwargs["topic"] == "edm/edm_demo_01/reports"
    assert isinstance(kwargs["payload"], bytes) and kwargs["payload"]

    props = kwargs["properties"]
    assert props["tenant_id"] == "demo"
    assert props["connector_id"] == "edm_demo_01"
    assert props["application_name"] == "bitshake_console"
    assert props["message_type"] == "adapter_report"
    assert props["content_type"] == "application/protobuf"
    assert int(props["valid_until"]) - int(props["dispatch_timestamp"]) == 120


@pytest.mark.asyncio
async def test_lazy_assembler_creation_per_application_name() -> None:
    transport = AsyncMock()
    client = ConnectorClient(config=_config(), transport=transport)

    await client.submit("app_one", [_event()])
    await client.submit("app_two", [_event()])

    assert set(client._assemblers.keys()) == {"app_one", "app_two"}


@pytest.mark.asyncio
async def test_first_report_flag_only_on_very_first_submit_across_apps() -> None:
    """F5-US2 AC6: first submit (across all apps) sequence_reset=True; later False;
    reset_session_id stable; sequence_number per app starts at 1."""
    transport = AsyncMock()
    client = ConnectorClient(config=_config(), transport=transport)

    await client.submit("app_one", [_event()])
    payload_one = transport.publish.call_args_list[0].kwargs["payload"]
    report_one = AdapterReport()
    report_one.ParseFromString(payload_one)

    await client.submit("app_two", [_event()])
    payload_two = transport.publish.call_args_list[1].kwargs["payload"]
    report_two = AdapterReport()
    report_two.ParseFromString(payload_two)

    assert report_one.sequence_reset is True
    assert report_two.sequence_reset is False
    assert report_one.reset_session_id == report_two.reset_session_id
    assert report_one.sequence_number == 1
    assert report_two.sequence_number == 1


@pytest.mark.asyncio
async def test_new_instance_has_new_reset_session_id() -> None:
    """F5-US2 AC7: ConnectorClient.stop() + new instance → new reset_session_id."""
    transport_a = AsyncMock()
    client_a = ConnectorClient(config=_config(), transport=transport_a)
    sid_a = client_a.reset_session_id
    await client_a.stop()

    transport_b = AsyncMock()
    client_b = ConnectorClient(config=_config(), transport=transport_b)
    sid_b = client_b.reset_session_id

    assert sid_a != sid_b


@pytest.mark.asyncio
async def test_lifecycle_delegates_to_transport() -> None:
    transport = AsyncMock()
    client = ConnectorClient(config=_config(), transport=transport)

    await client.start()
    await client.stop()

    transport.start.assert_awaited_once()
    transport.stop.assert_awaited_once()
