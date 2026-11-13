"""Retry + Dead-Letter-Queue.

Spec reference: EE-04-F3 Retry & Dead-Letter-Queue.

AC:
- AC1: 1× sofort retry
- AC2: Exponential Backoff: 1s → 2s → 4s, max 60s
- AC3: TTL-Ablauf → DLQ (lokal, append-only)
- AC4: TTL pro Typ: adapter_report 120s, raw_data_upload 300s, command_ack 60s
- AC5: DLQ beim Start geloggt (kein Auto-Retry)
"""

from __future__ import annotations

from core.signals.enums import MessageType

TTL_SECONDS: dict[MessageType, int] = {
    MessageType.ADAPTER_REPORT: 120,
    MessageType.RAW_DATA_UPLOAD: 300,
    MessageType.COMMAND_ACK: 60,
}


class RetryManager:
    def __init__(self) -> None:
        raise NotImplementedError  # EE-04-F3-US1..US3
