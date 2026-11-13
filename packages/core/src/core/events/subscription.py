# core/src/core/events/subscription.py

"""Event Subscription — Filter pro App.

Referenz: EE-07-F2-US2 — `event_name`-Match. Filter-Mechanismus auf Property-Ebene
ist Post-MVP (siehe F2 Out-of-Scope).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EventSubscription:
    """Selektiert Events nach `event_name`."""

    event_name: str
