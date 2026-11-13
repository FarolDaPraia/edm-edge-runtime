# core/utils/value_sample.py

"""ValueSample / RawSignalSample — Rohwerte der Ingest-Schicht.

ValueSample stammt aus dem alten EDM-SDK. RawSignalSample ist die
strukturierte Ausgabe einer FormatSource (EE-06-F2-US1): ein Eintrag pro
extrahiertem Rohwert, mit Join-Feldern fuer die MappingEngine.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class ValueSample:
    value: Any
    timestamp: float
    source_id: str | None = None
    raw: Any = None


@dataclass(frozen=True)
class RawSignalSample:
    """One decoded sample from a FormatSource (pre-mapping).

    - signal_path: vendor_signal join anchor (e.g. Modbus register address as str)
    - raw_value: numeric value after data_type decode + scale_factor
    - source_id: signal_id from signals[] config (explicit join key to mapping[])
    - received_at: arrival/decode timestamp; None if FormatSource cannot stamp
    """

    signal_path: str
    raw_value: Any
    source_id: str | None = None
    received_at: datetime | None = None
