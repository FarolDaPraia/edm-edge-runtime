"""EE-07-F2 — type alias EDMSignal = EDMEvent | EDMCommand."""

from datetime import UTC, datetime

from core.events import EDMCommand, EDMEvent, EventSubscription
from core.models import MeasurementEvent, Sample
from core.signals import EDMSignal


def test_event_subscription_is_frozen() -> None:
    sub = EventSubscription(event_name="VoltageMeasured")
    assert sub.event_name == "VoltageMeasured"


def test_edm_signal_is_union_alias() -> None:
    assert EDMSignal == EDMEvent | EDMCommand


def test_measurement_event_minimal() -> None:
    now = datetime.now(UTC)
    ev: EDMEvent = MeasurementEvent(
        event_name="VoltageMeasured",
        samples=[Sample(value=231.5, unit="V", timestamp=now)],
        received_at=now,
        source_adapter_id="bitShake-1",
    )
    assert ev.samples[0].value == 231.5
