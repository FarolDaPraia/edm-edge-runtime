"""K3 Wire-Format Validator (EE-08-F7).

Subscribed parallel zur Lambda auf AWS IoT Core (`edm/+/reports`),
decoded Protobuf-Bytes und validiert Header/Body/User-Properties gegen K3.

Output: JSON-Lines auf stdout. Jede Zeile ist ein Validation-Record:
  {"status": "OK"|"FAIL"|"GAP"|"REORDER"|"SESSION", ...}

Pre-Task (vor Live-Run): AWS IoT Policy mit iot:Subscribe + iot:Receive auf
`edm/+/reports` für das Cert. Siehe DEPLOY_NOTES.md.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import ssl
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

import aiomqtt
from connector_client.proto import AdapterReport

logger = logging.getLogger("iot_listener")


# ---------------------------------------------------------------------------
# US3: SequenceTracker
# ---------------------------------------------------------------------------


@dataclass
class SequenceTracker:
    last_sequence: dict[str, int] = field(default_factory=dict)
    current_session: str | None = None
    counts: dict[str, dict[str, int]] = field(default_factory=dict)

    def record(self, app: str, seq: int) -> None:
        bucket = self.counts.setdefault(app, {"reports": 0, "gaps": 0, "reorders": 0})
        bucket["reports"] += 1

    def gap(self, app: str) -> None:
        self.counts.setdefault(app, {"reports": 0, "gaps": 0, "reorders": 0})["gaps"] += 1

    def reorder(self, app: str) -> None:
        self.counts.setdefault(app, {"reports": 0, "gaps": 0, "reorders": 0})["reorders"] += 1

    def reset_for_session(self) -> None:
        self.last_sequence = {}

    def update(self, app: str, seq: int, session_id: str) -> list[dict]:
        out: list[dict] = []
        if self.current_session is not None and session_id != self.current_session:
            out.append({"status": "SESSION", "old": self.current_session, "new": session_id})
            self.reset_for_session()
        self.current_session = session_id

        last = self.last_sequence.get(app)
        if last is not None:
            if seq > last + 1:
                out.append({"status": "GAP", "app": app, "expected": last + 1, "got": seq})
                self.gap(app)
            elif seq < last:
                out.append({"status": "REORDER", "app": app, "last": last, "got": seq})
                self.reorder(app)
        self.last_sequence[app] = seq
        self.record(app, seq)
        return out

    def summary(self) -> dict[str, dict[str, int]]:
        return {app: dict(c) for app, c in self.counts.items()}


# ---------------------------------------------------------------------------
# US2: Validation
# ---------------------------------------------------------------------------


_REQUIRED_HEADER_FIELDS = (
    "connector_id",
    "application_name",
    "sequence_number",
    "reset_session_id",
)
_REQUIRED_USER_PROPS = (
    "tenant_id",
    "connector_id",
    "application_name",
    "dispatch_timestamp",
    "valid_until",
    "message_type",
    "message_id",
    "content_type",
)


def validate_report(report: AdapterReport) -> list[str]:
    errors: list[str] = []
    for field_name in _REQUIRED_HEADER_FIELDS:
        if not getattr(report, field_name):
            errors.append(f"header.{field_name} missing or empty")
    if not report.HasField("create_datetime"):
        errors.append("header.create_datetime missing")
    if not report.connector_version:
        errors.append("header.connector_version missing")

    if not report.events:
        errors.append("body.events empty")
    for i, event in enumerate(report.events):
        if not event.event_name:
            errors.append(f"event[{i}].event_name empty")
        if not event.HasField("received_at"):
            errors.append(f"event[{i}].received_at missing")
        if not event.source_adapter_id:
            errors.append(f"event[{i}].source_adapter_id empty")
        if not event.samples:
            errors.append(f"event[{i}].samples empty")
        for j, sample in enumerate(event.samples):
            if not sample.unit:
                errors.append(f"event[{i}].sample[{j}].unit empty")
    return errors


def validate_user_properties(user_props: dict[str, str], report: AdapterReport) -> list[str]:
    errors: list[str] = []
    for key in _REQUIRED_USER_PROPS:
        if key not in user_props:
            errors.append(f"user-property {key} missing")
    if user_props.get("application_name") != report.application_name:
        errors.append(
            f"user-property/header application_name mismatch "
            f"({user_props.get('application_name')!r} vs {report.application_name!r})"
        )
    if user_props.get("connector_id") != report.connector_id:
        errors.append(
            f"user-property/header connector_id mismatch "
            f"({user_props.get('connector_id')!r} vs {report.connector_id!r})"
        )
    return errors


# ---------------------------------------------------------------------------
# US1: MQTT Subscribe + Decode loop
# ---------------------------------------------------------------------------


def _build_tls_context(ca: Path, cert: Path, key: Path) -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=str(ca))
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(certfile=str(cert), keyfile=str(key))
    return ctx


def _emit(record: dict) -> None:
    sys.stdout.write(json.dumps(record) + "\n")
    sys.stdout.flush()


@asynccontextmanager
async def _client(
    endpoint: str,
    port: int,
    ca: Path,
    cert: Path,
    key: Path,
    client_id: str,
) -> AsyncIterator[aiomqtt.Client]:
    tls_ctx = _build_tls_context(ca, cert, key)
    async with aiomqtt.Client(
        hostname=endpoint,
        port=port,
        identifier=client_id,
        tls_context=tls_ctx,
        protocol=aiomqtt.ProtocolVersion.V5,
    ) as client:
        yield client


def _user_props(message: aiomqtt.Message) -> dict[str, str]:
    """Extract MQTT v5 user properties as flat dict."""
    props = getattr(message, "properties", None)
    if props is None:
        return {}
    user_property = getattr(props, "UserProperty", None) or []
    return {k: v for k, v in user_property}


async def listen(
    endpoint: str,
    port: int,
    ca: Path,
    cert: Path,
    key: Path,
    client_id: str,
    topic: str = "edm/+/reports",
) -> None:
    tracker = SequenceTracker()
    last_summary = time.monotonic()

    async with _client(endpoint, port, ca, cert, key, client_id) as client:
        await client.subscribe(topic)
        async for message in client.messages:
            payload = bytes(message.payload) if message.payload is not None else b""
            try:
                report = AdapterReport()
                report.ParseFromString(payload)
            except Exception as exc:
                logger.error("decode error: %s — bytes preview: %r", exc, payload[:64])
                _emit(
                    {
                        "status": "FAIL",
                        "reason": "decode_error",
                        "error": str(exc),
                        "preview": payload[:64].hex(),
                    }
                )
                continue

            user_props = _user_props(message)
            errors = validate_report(report) + validate_user_properties(user_props, report)
            if errors:
                _emit(
                    {
                        "status": "FAIL",
                        "reason": "; ".join(errors),
                        "connector_id": report.connector_id,
                        "application_name": report.application_name,
                        "sequence_number": report.sequence_number,
                    }
                )
                continue

            sequence_records = tracker.update(
                report.application_name,
                report.sequence_number,
                report.reset_session_id,
            )
            for rec in sequence_records:
                _emit(rec)

            _emit(
                {
                    "status": "OK",
                    "connector_id": report.connector_id,
                    "application_name": report.application_name,
                    "sequence_number": report.sequence_number,
                }
            )

            if time.monotonic() - last_summary > 60.0:
                _emit({"status": "STATS", "summary": tracker.summary()})
                last_summary = time.monotonic()


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="K3 Wire-Format Validator")
    parser.add_argument("--endpoint", default=os.environ.get("AWS_IOT_ENDPOINT", ""))
    parser.add_argument("--port", type=int, default=int(os.environ.get("AWS_IOT_PORT", "8883")))
    parser.add_argument("--ca", type=Path, default=Path(os.environ.get("AWS_IOT_CA_PATH", "")))
    parser.add_argument("--cert", type=Path, default=Path(os.environ.get("AWS_IOT_CERT_PATH", "")))
    parser.add_argument("--key", type=Path, default=Path(os.environ.get("AWS_IOT_KEY_PATH", "")))
    parser.add_argument(
        "--client-id",
        default=os.environ.get("AWS_IOT_LISTENER_CLIENT_ID", "k3-validator"),
        help="MQTT client identifier. Must match an iot:Connect resource ARN "
        "in the cert's IoT policy. Default 'k3-validator'.",
    )
    parser.add_argument("--topic", default="edm/+/reports")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    if sys.platform == "win32":
        # paho-mqtt registers the TLS socket via loop.add_reader/add_writer,
        # which ProactorEventLoop (Windows default since 3.8) does not implement.
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        for stream in (sys.stdout, sys.stderr):
            reconfigure = getattr(stream, "reconfigure", None)
            if reconfigure is not None:
                reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    args = _parse_args(argv)
    if not args.endpoint:
        logger.error("AWS_IOT_ENDPOINT required (env or --endpoint)")
        return 2
    asyncio.run(
        listen(
            args.endpoint,
            args.port,
            args.ca,
            args.cert,
            args.key,
            args.client_id,
            args.topic,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
