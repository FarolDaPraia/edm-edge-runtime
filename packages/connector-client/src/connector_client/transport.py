"""IoTCoreTransport — mTLS MQTT zu AWS IoT Core (EE-08-F4).

Umbenannt von MqttTransport, da `adapter.ingest.transport.MqttTransport`
bereits als bitShake-Source-Transport existiert.
"""

from __future__ import annotations

import asyncio
import logging
import ssl
from contextlib import suppress
from pathlib import Path

import aiomqtt
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.properties import Properties as PahoProperties

logger = logging.getLogger(__name__)


class IoTCoreTransport:
    def __init__(
        self,
        endpoint: str,
        port: int,
        ca_path: Path,
        cert_path: Path,
        key_path: Path,
        client_id: str,
        reconnect_interval: float = 5.0,
    ) -> None:
        self._endpoint = endpoint
        self._port = port
        self._ca_path = ca_path
        self._cert_path = cert_path
        self._key_path = key_path
        self._client_id = client_id
        self._reconnect_interval = reconnect_interval
        self._client: aiomqtt.Client | None = None
        self._task: asyncio.Task[None] | None = None
        self._connected = asyncio.Event()
        self._stop_requested = asyncio.Event()

    def _build_tls_context(self) -> ssl.SSLContext:
        ctx = ssl.create_default_context(cafile=str(self._ca_path))
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(certfile=str(self._cert_path), keyfile=str(self._key_path))
        return ctx

    async def _run(self) -> None:
        tls_context = self._build_tls_context()
        attempt = 0
        while not self._stop_requested.is_set():
            attempt += 1
            try:
                async with aiomqtt.Client(
                    hostname=self._endpoint,
                    port=self._port,
                    identifier=self._client_id,
                    tls_context=tls_context,
                    protocol=aiomqtt.ProtocolVersion.V5,
                ) as client:
                    self._client = client
                    self._connected.set()
                    if attempt == 1:
                        logger.info(
                            "IoTCoreTransport connected: %s:%d (TLS≥1.2 mTLS)",
                            self._endpoint,
                            self._port,
                        )
                    else:
                        logger.info(
                            "IoTCoreTransport reconnected after %d attempt(s): %s:%d",
                            attempt,
                            self._endpoint,
                            self._port,
                        )
                    await self._stop_requested.wait()
            except aiomqtt.MqttError as exc:
                self._connected.clear()
                self._client = None
                logger.warning(
                    "IoTCoreTransport connection lost to %s:%d: %s — reconnecting in %.1fs",
                    self._endpoint,
                    self._port,
                    exc,
                    self._reconnect_interval,
                )
                if self._stop_requested.is_set():
                    break
                with suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(
                        self._stop_requested.wait(),
                        timeout=self._reconnect_interval,
                    )
            except Exception as exc:
                logger.error(
                    "IoTCoreTransport unrecoverable error to %s:%d: %s",
                    self._endpoint,
                    self._port,
                    exc,
                )
                raise
            finally:
                self._connected.clear()
                self._client = None

    async def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="iot-core-transport")
        # Wait until connection established (or task fails)
        done, _ = await asyncio.wait(
            [self._task, asyncio.create_task(self._connected.wait())],
            return_when=asyncio.FIRST_COMPLETED,
        )
        if self._task in done and self._task.exception() is not None:
            raise self._task.exception()  # type: ignore[misc]

    async def stop(self) -> None:
        self._stop_requested.set()
        if self._task is not None:
            with suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def publish(
        self,
        topic: str,
        payload: bytes,
        properties: dict[str, str],
        qos: int = 1,
    ) -> None:
        """Publish payload with MQTT v5 user properties.

        Properties dict is passed through 1:1 — caller (ConnectorClient) is
        responsible for building the K3 3B §5 set. Transport does no defaulting.
        """
        if self._client is None:
            raise RuntimeError(
                "IoTCoreTransport.publish: not connected "
                "(either before start() or during reconnect window). "
                "Caller is responsible for retry semantics — see EE-08-F4-US3 AC4."
            )

        mqtt_props = PahoProperties(PacketTypes.PUBLISH)
        mqtt_props.UserProperty = [(k, v) for k, v in properties.items()]

        await self._client.publish(
            topic,
            payload=payload,
            qos=qos,
            retain=False,
            properties=mqtt_props,
        )
