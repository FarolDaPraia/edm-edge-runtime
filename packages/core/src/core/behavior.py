# core/src/core/behavior.py

"""Behavior-Konstanten.

Spec reference: EE-07-F7-US1.

`LOW_FREQ_DELTA` ist global für MVP — Post-MVP pro-Signal konfigurierbar (siehe
F7 Out-of-Scope).
"""

from __future__ import annotations

LOW_FREQ_DELTA: float = 0.1
"""Mindest-Delta für `LOW_FREQ`-Trigger: `abs(new - last) >= LOW_FREQ_DELTA`."""
