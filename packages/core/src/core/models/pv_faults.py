# core/src/core/models/pv_faults.py

"""SUN2000 fault-code lookup table (EE-10-F3-US3).

Source: Huawei SUN2000MA Modbus Interface Definitions, Issue 08 (2024-07-04),
Chapter 4 (Fault Code List). Codes are passed verbatim from register 32008.
"""

from __future__ import annotations

FAULT_CODES: dict[int, str] = {
    1: "Grid overvoltage",
    2: "Grid undervoltage",
    3: "Grid over-frequency",
    4: "Grid under-frequency",
    5: "Grid power supply failure",
    6: "DC overvoltage",
    7: "Insulation resistance too low",
    8: "Output overcurrent",
    9: "Abnormal power grid",
    10: "Grid voltage unbalance",
}


def lookup(fault_code: int) -> str:
    """Return a human-readable fault description, or a generic placeholder.

    Unknown codes resolve to ``"Unknown fault code {code}"`` so consumers
    always have a non-empty description (EE-10-F3-US3-AC2).
    """
    return FAULT_CODES.get(fault_code, f"Unknown fault code {fault_code}")
