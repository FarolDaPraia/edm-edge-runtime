"""EE-08-F4-US1 — IoTCoreTransport Klasse + mTLS-Connect."""

from __future__ import annotations

import ssl
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from connector_client.transport import IoTCoreTransport


@pytest.fixture
def cert_paths(tmp_path: Path) -> tuple[Path, Path, Path]:
    ca = tmp_path / "ca.pem"
    cert = tmp_path / "cert.pem"
    key = tmp_path / "key.pem"
    for p in (ca, cert, key):
        p.write_text("# placeholder")
    return ca, cert, key


def test_constructor_stores_all_required_args(cert_paths: tuple[Path, Path, Path]) -> None:
    ca, cert, key = cert_paths
    transport = IoTCoreTransport(
        endpoint="iot.example.com",
        port=8883,
        ca_path=ca,
        cert_path=cert,
        key_path=key,
        client_id="edm_test",
    )
    assert transport._endpoint == "iot.example.com"
    assert transport._port == 8883
    assert transport._ca_path == ca
    assert transport._cert_path == cert
    assert transport._key_path == key
    assert transport._client_id == "edm_test"


def test_tls_context_builder_enforces_min_tls12(
    cert_paths: tuple[Path, Path, Path],
) -> None:
    ca, cert, key = cert_paths

    fake_ctx = MagicMock(spec=ssl.SSLContext)

    with patch("ssl.create_default_context", return_value=fake_ctx):
        transport = IoTCoreTransport(
            endpoint="iot.example.com",
            port=8883,
            ca_path=ca,
            cert_path=cert,
            key_path=key,
            client_id="edm_test",
        )
        ctx = transport._build_tls_context()

    assert ctx is fake_ctx
    assert fake_ctx.minimum_version == ssl.TLSVersion.TLSv1_2
    fake_ctx.load_cert_chain.assert_called_once_with(certfile=str(cert), keyfile=str(key))


@pytest.mark.asyncio
async def test_start_invokes_aiomqtt_client_with_tls_params(
    cert_paths: tuple[Path, Path, Path],
) -> None:
    ca, cert, key = cert_paths

    fake_client = AsyncMock()
    fake_client.__aenter__.return_value = fake_client
    fake_client.__aexit__.return_value = None

    fake_ctx = MagicMock(spec=ssl.SSLContext)

    with (
        patch("connector_client.transport.aiomqtt.Client", return_value=fake_client) as mqtt_cls,
        patch("ssl.create_default_context", return_value=fake_ctx),
    ):
        transport = IoTCoreTransport(
            endpoint="iot.example.com",
            port=8883,
            ca_path=ca,
            cert_path=cert,
            key_path=key,
            client_id="edm_test",
        )
        await transport.start()
        await transport.stop()

    assert mqtt_cls.call_count == 1
    kwargs = mqtt_cls.call_args.kwargs
    assert kwargs["hostname"] == "iot.example.com"
    assert kwargs["port"] == 8883
    assert kwargs["identifier"] == "edm_test"
    assert kwargs["tls_context"] is fake_ctx


@pytest.mark.asyncio
async def test_publish_passes_properties_through_unchanged(
    cert_paths: tuple[Path, Path, Path],
) -> None:
    """F4-US2 AC3/AC10: properties dict reaches aiomqtt unchanged."""
    ca, cert, key = cert_paths

    fake_client = AsyncMock()
    fake_client.__aenter__.return_value = fake_client
    fake_client.__aexit__.return_value = None

    fake_ctx = MagicMock(spec=ssl.SSLContext)

    with (
        patch("connector_client.transport.aiomqtt.Client", return_value=fake_client),
        patch("ssl.create_default_context", return_value=fake_ctx),
    ):
        transport = IoTCoreTransport("iot.example.com", 8883, ca, cert, key, client_id="edm_test")
        await transport.start()

        properties = {
            "tenant_id": "demo",
            "connector_id": "edm_demo_01",
            "application_name": "bitshake_console",
            "dispatch_timestamp": "1735689600",
            "valid_until": "1735689720",
            "message_type": "adapter_report",
            "message_id": "abc-123",
            "content_type": "application/protobuf",
        }
        await transport.publish(
            topic="edm/edm_demo_01/reports",
            payload=b"\x08\x01",
            properties=properties,
        )

        await transport.stop()

    assert fake_client.publish.await_count == 1
    args, kwargs = fake_client.publish.call_args
    assert args[0] == "edm/edm_demo_01/reports"
    assert kwargs["payload"] == b"\x08\x01"
    assert kwargs["qos"] == 1
    assert kwargs["retain"] is False
    forwarded = dict(kwargs["properties"].UserProperty)
    assert forwarded == properties


@pytest.mark.asyncio
async def test_publish_qos_parameter_supported(
    cert_paths: tuple[Path, Path, Path],
) -> None:
    """F4-US2 AC7: QoS 2 als Parameter unterstützt."""
    ca, cert, key = cert_paths
    fake_client = AsyncMock()
    fake_client.__aenter__.return_value = fake_client
    fake_client.__aexit__.return_value = None
    fake_ctx = MagicMock(spec=ssl.SSLContext)

    with (
        patch("connector_client.transport.aiomqtt.Client", return_value=fake_client),
        patch("ssl.create_default_context", return_value=fake_ctx),
    ):
        transport = IoTCoreTransport("iot.example.com", 8883, ca, cert, key, client_id="edm_test")
        await transport.start()
        await transport.publish("topic", b"x", {}, qos=2)
        await transport.stop()

    assert fake_client.publish.call_args.kwargs["qos"] == 2


@pytest.mark.asyncio
async def test_publish_before_start_raises(cert_paths: tuple[Path, Path, Path]) -> None:
    ca, cert, key = cert_paths
    transport = IoTCoreTransport("iot.example.com", 8883, ca, cert, key, client_id="edm_test")
    with pytest.raises(RuntimeError, match="not connected"):
        await transport.publish("t", b"", {})


@pytest.mark.asyncio
async def test_reconnect_loop_retries_after_mqtt_error(
    cert_paths: tuple[Path, Path, Path],
) -> None:
    """F4-US3 AC1/AC2/AC3: connection-loss → warning log → reconnect → info log."""
    import aiomqtt

    ca, cert, key = cert_paths

    # Build two fake clients: first one raises MqttError on enter, second succeeds
    fake_client_fail = AsyncMock()
    fake_client_fail.__aenter__.side_effect = aiomqtt.MqttError("simulated drop")

    fake_client_ok = AsyncMock()
    fake_client_ok.__aenter__.return_value = fake_client_ok
    fake_client_ok.__aexit__.return_value = None

    fake_ctx = MagicMock(spec=ssl.SSLContext)

    with (
        patch(
            "connector_client.transport.aiomqtt.Client",
            side_effect=[fake_client_fail, fake_client_ok],
        ) as mqtt_cls,
        patch("ssl.create_default_context", return_value=fake_ctx),
    ):
        transport = IoTCoreTransport(
            "iot.example.com",
            8883,
            ca,
            cert,
            key,
            client_id="edm_test",
            reconnect_interval=0.01,
        )
        await transport.start()
        await transport.stop()

    # Two construction attempts means the reconnect loop fired
    assert mqtt_cls.call_count == 2
