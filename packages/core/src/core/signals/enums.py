# core/signals/enums.py

"""Runtime-Enums für Behavior und Message-Type.

Scope: Interne Laufzeit-Enums. KEINE EDM-Domain-Enums.

OQ-6 (2026-04-24): Die MappingEngine validiert EDM-Signale nicht gegen eine
externe Enum-Quelle, sondern gegen Konsistenz innerhalb des Mapping-Files
selbst. Der "Enum" ist implizit durch das Mapping definiert (siehe EE-02-F3-US3
und `adapter.normalize.mapping_engine`).
"""

from __future__ import annotations

from enum import StrEnum


class BehaviorType(StrEnum):
    HIGH_FREQ_1S = "HIGH_FREQ_1S"
    LOW_FREQ = "LOW_FREQ"
    FLANK = "FLANK"
    ONE_CHANGE = "ONE_CHANGE"


class DeviceStatus(StrEnum):
    """SUN2000 device status values (EE-10-F3-US1).

    Maps the SUN2000MA Issue 08 Table 3-2 register codes to semantic states
    consumed by ``DeviceStatusChanged`` DomainEvents.
    """

    RUNNING = "running"
    FAULT = "fault"
    SHUTDOWN = "shutdown"
    STANDBY = "standby"


class AggregationStrategy(StrEnum):
    ATOMIC_SNAPSHOT = "atomic_snapshot"


class MessageType(StrEnum):
    ADAPTER_REPORT = "adapter_report"
    RAW_DATA_UPLOAD = "raw_data_upload"
    COMMAND_ACK = "command_ack"
