"""EE-10-F3-US2 — PvDomainEventMapper unit tests."""

from __future__ import annotations

from adapter.normalize.pv_mapper import (
    SIGNAL_DEVICE_STATUS,
    SIGNAL_FAULT_CODE,
    PvDomainEventMapper,
)
from core.models.pv_events import DeviceStatusChanged, FaultDetected
from core.signals.enums import DeviceStatus


def test_mapper_handles_pv_signals() -> None:
    mapper = PvDomainEventMapper()
    assert mapper.handles(SIGNAL_DEVICE_STATUS) is True
    assert mapper.handles(SIGNAL_FAULT_CODE) is True
    assert mapper.handles("active_power_total") is False


def test_device_status_change_returns_typed_event() -> None:
    """US2-AC2: device_status + change → DeviceStatusChanged."""
    mapper = PvDomainEventMapper()
    event = mapper.map(SIGNAL_DEVICE_STATUS, raw_value=0x0808, previous_value=0x0200)
    assert isinstance(event, DeviceStatusChanged)
    assert event.status is DeviceStatus.FAULT
    assert event.previous_status is DeviceStatus.RUNNING


def test_device_status_unknown_register_code_returns_none() -> None:
    """Unknown raw status codes are dropped rather than raising."""
    mapper = PvDomainEventMapper()
    event = mapper.map(SIGNAL_DEVICE_STATUS, raw_value=0x9999, previous_value=0x0200)
    assert event is None


def test_device_status_initial_observation_has_no_previous() -> None:
    """previous_value=None → previous_status=None on the event."""
    mapper = PvDomainEventMapper()
    event = mapper.map(SIGNAL_DEVICE_STATUS, raw_value=0x0200, previous_value=None)
    assert isinstance(event, DeviceStatusChanged)
    assert event.status is DeviceStatus.RUNNING
    assert event.previous_status is None


def test_fault_code_nonzero_returns_fault_detected() -> None:
    """US2-AC3: fault_code != 0 → FaultDetected with looked-up description."""
    mapper = PvDomainEventMapper()
    event = mapper.map(SIGNAL_FAULT_CODE, raw_value=2, previous_value=0)
    assert isinstance(event, FaultDetected)
    assert event.fault_code == 2
    assert event.fault_description == "Grid undervoltage"


def test_fault_code_zero_returns_none() -> None:
    """US2-AC4: fault_code == 0 → None (no event)."""
    mapper = PvDomainEventMapper()
    event = mapper.map(SIGNAL_FAULT_CODE, raw_value=0, previous_value=2)
    assert event is None


def test_fault_code_unknown_uses_placeholder_description() -> None:
    mapper = PvDomainEventMapper()
    event = mapper.map(SIGNAL_FAULT_CODE, raw_value=999, previous_value=0)
    assert isinstance(event, FaultDetected)
    assert event.fault_description == "Unknown fault code 999"


def test_unmapped_signal_returns_none() -> None:
    mapper = PvDomainEventMapper()
    assert mapper.map("active_power_total", raw_value=15.0, previous_value=10.0) is None
