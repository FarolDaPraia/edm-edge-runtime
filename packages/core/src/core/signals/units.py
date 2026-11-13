# core/signals/units.py

"""Canonical edge-side unit set (EE-07-F6-US2).

This is the single source of truth for valid `signals[].unit` values across
all adapter configurations on the edge. Adapter Pydantic schemas declare unit
as a string (`SignalEntry.unit: str`), and the MappingEngine then verifies
membership against `KNOWN_UNITS` at adapter start.

The set is hardcoded for EE-07 because there is no edge-side EDM-File loader
yet. Once the loader exists, this module will be replaced by a runtime-loaded
`Shared.Units.Unit` enum from the EDM file (separate epic).

When a new adapter needs a unit not listed here, extend this set — do **not**
add per-adapter unit lists in YAML or in adapter code.
"""

from __future__ import annotations

KNOWN_UNITS: frozenset[str] = frozenset(
    {
        "V",
        "A",
        "W",
        "kW",
        "kWh",
        "Wh",
        "Hz",
        "deg",
    }
)
