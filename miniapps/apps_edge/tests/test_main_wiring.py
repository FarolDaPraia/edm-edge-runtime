"""EE-08-F9-US1 — main.run() wiring + lifecycle order."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

CONNECTOR_YAML = """
edm:
  connector_id: edm_demo_01
  tenant_id: demo

cloud:
  endpoint: iot.example.com
  port: 8883
  topic_template: "edm/{connector_id}/reports"
  tls:
    ca: /tmp/ca.pem
    cert: /tmp/cert.pem
    key: /tmp/key.pem
""".strip()


@pytest.mark.asyncio
async def test_run_completes_startup_and_shutdown_without_hangs(
    tmp_path: Path,
) -> None:
    """AC8: run() with --duration 5 and Mock-bitShake-Broker → clean start+stop."""
    from apps_edge import main as main_module

    connector_yaml = tmp_path / "connector.yaml"
    connector_yaml.write_text(CONNECTOR_YAML, encoding="utf-8")

    bitshake_config = Path("hw_adapters/bitShake/config.yaml").resolve()  # noqa: ASYNC240
    assert bitshake_config.exists(), "EE-07 bitShake config required for this test"

    fake_bitshake_transport = AsyncMock()
    # bitshake_transport.start() is the long-running call in run() — it must
    # block until the duration timeout. Use an event that's never set.
    import asyncio

    async def _block_forever() -> None:
        await asyncio.Event().wait()

    fake_bitshake_transport.start.side_effect = _block_forever
    fake_bitshake_transport.on_raw_message = lambda *_a, **_kw: None

    fake_iot_transport = AsyncMock()

    with (
        patch(
            "apps_edge.main.MqttTransport",
            return_value=fake_bitshake_transport,
        ),
        patch(
            "apps_edge.main.IoTCoreTransport",
            return_value=fake_iot_transport,
        ),
    ):
        rc = await main_module.run(
            config_path=bitshake_config,
            connector_config_path=connector_yaml,
            duration=0.5,
        )

    assert rc == 0
    fake_iot_transport.start.assert_awaited()
    fake_iot_transport.stop.assert_awaited()
    fake_bitshake_transport.start.assert_awaited()
    fake_bitshake_transport.stop.assert_awaited()
