"""EE-10-F3-US1 + US3 — PV DomainEvent schemas + fault-code lookup."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from core.models.domain import DomainEvent
from core.models.pv_events import DeviceStatusChanged, FaultDetected
from core.models.pv_faults import FAULT_CODES, lookup
from core.signals.enums import DeviceStatus

# --- US1-AC1+AC4: DeviceStatusChanged --------------------------------------


def test_device_status_changed_minimal_construction() -> None:
    now = datetime.now(tz=UTC)
    event = DeviceStatusChanged(status=DeviceStatus.RUNNING, received_at=now)
    assert event.event_name == "DeviceStatusChanged"
    assert event.status is DeviceStatus.RUNNING
    assert event.previous_status is None
    assert event.received_at == now


def test_device_status_changed_with_previous_status() -> None:
    now = datetime.now(tz=UTC)
    event = DeviceStatusChanged(
        status=DeviceStatus.FAULT,
        previous_status=DeviceStatus.RUNNING,
        received_at=now,
    )
    assert event.status is DeviceStatus.FAULT
    assert event.previous_status is DeviceStatus.RUNNING


def test_device_status_changed_inherits_domain_event() -> None:
    """US1-AC4: must inherit from DomainEvent base."""
    assert issubclass(DeviceStatusChanged, DomainEvent)


# --- US1-AC2+AC4: FaultDetected -------------------------------------------


def test_fault_detected_construction() -> None:
    now = datetime.now(tz=UTC)
    event = FaultDetected(
        fault_code=2,
        fault_description="Grid undervoltage",
        received_at=now,
    )
    assert event.event_name == "FaultDetected"
    assert event.fault_code == 2
    assert event.fault_description == "Grid undervoltage"


def test_fault_detected_inherits_domain_event() -> None:
    assert issubclass(FaultDetected, DomainEvent)


# --- US1-AC3: DeviceStatus enum --------------------------------------------


def test_device_status_enum_members() -> None:
    members = {m.value for m in DeviceStatus}
    assert members == {"running", "fault", "shutdown", "standby"}


# --- US1-AC5: serialization round-trip ------------------------------------


def test_device_status_changed_roundtrip_with_optional_previous() -> None:
    now = datetime.now(tz=UTC)
    original = DeviceStatusChanged(
        status=DeviceStatus.STANDBY,
        previous_status=None,
        received_at=now,
    )
    payload = original.model_dump_json()
    decoded = DeviceStatusChanged.model_validate_json(payload)
    assert decoded == original
    assert decoded.previous_status is None


def test_fault_detected_roundtrip() -> None:
    now = datetime.now(tz=UTC)
    original = FaultDetected(
        fault_code=7, fault_description="Insulation resistance too low", received_at=now
    )
    decoded = FaultDetected.model_validate_json(original.model_dump_json())
    assert decoded == original


# --- US3: FAULT_CODES lookup ----------------------------------------------


def test_fault_codes_table_contains_codes_1_to_10() -> None:
    """US3-AC3: codes 1..10 from SUN2000MA Issue 08, Chapter 4."""
    for code in range(1, 11):
        assert code in FAULT_CODES, f"missing code {code}"
        assert isinstance(FAULT_CODES[code], str)
        assert FAULT_CODES[code].strip() != ""


@pytest.mark.parametrize(
    "code,expected",
    [
        (1, "Grid overvoltage"),
        (2, "Grid undervoltage"),
        (5, "Grid power supply failure"),
        (10, "Grid voltage unbalance"),
    ],
)
def test_lookup_returns_known_descriptions(code: int, expected: str) -> None:
    assert lookup(code) == expected


def test_lookup_unknown_code_falls_back_to_placeholder() -> None:
    """US3-AC2: unknown codes resolve to a placeholder, never empty."""
    assert lookup(999) == "Unknown fault code 999"
