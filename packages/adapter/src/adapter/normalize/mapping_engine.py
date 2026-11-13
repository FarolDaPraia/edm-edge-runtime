# adapter/normalize/mapping_engine.py

"""MappingEngine — declarative signal_id → EDM-event lookup with self-consistency validation.

References:
- EE-02-F3 (original declarative-lookup contract)
- EE-07-F1-US1 / F1-US2 (event-centric MappingEntry/MappingSample schema)
- EE-07-F6-US1 (FK + uniqueness validation, collect-all behaviour)
- EE-07-F6-US2 (unit-membership validation against core.signals.units.KNOWN_UNITS)

Validation rules implemented here (Regel 1–5, 9):
1. signals[].id is unique
2. mapping[].samples[].signal_id exists in signals[].id (FK check)
3. signals[].id without a referencing mapping is an orphan signal
4. A signal_id maps to at most one mapping[] event (double-trigger guard)
5. signals[].unit is a member of core.signals.units.KNOWN_UNITS
9. signals[] and mapping[] are non-empty

Rules 6 (behavior-enum) and 8 (reserved-keys) are enforced by Pydantic
validators in F1-US1 (MappingEntry/MappingSample) and not duplicated here.
"""

from __future__ import annotations

from typing import Any

from core.signals.units import KNOWN_UNITS

from adapter.config import MappingEntry, SignalEntry


class MappingEngine:
    def __init__(
        self,
        signals: list[dict[str, Any]] | list[SignalEntry],
        mapping: list[MappingEntry],
    ) -> None:
        self._signals: list[dict[str, Any]] = [
            s if isinstance(s, dict) else s.model_dump() for s in signals
        ]
        self._mapping: list[MappingEntry] = mapping
        self.validate_self_consistency()
        self._load()

    def _load(self) -> None:
        """Build the event-centric lookup table consumed by F7's EventBuilder.

        For every ``signal_id`` we record the ``(edm_event, sample_index)``
        pair so an incoming sample can be routed to the correct event slot
        in O(1). The full ResolvedMapping API (behavior, strategy,
        static_fields, …) is shaped in F7.
        """
        self._signal_to_event_pos: dict[str, tuple[str, int]] = {}
        for entry in self._mapping:
            for idx, sample in enumerate(entry.samples):
                self._signal_to_event_pos[sample.signal_id] = (entry.edm_event, idx)

    def resolve(self, signal_id: str) -> str | None:
        """Return the edm_event that ``signal_id`` is mapped to, or None.

        Full ResolvedMapping API (with sample position, behavior, …) lands in F7.
        """
        pair = self._signal_to_event_pos.get(signal_id)
        return pair[0] if pair is not None else None

    def validate_self_consistency(self) -> None:
        """Run all F6-US1 rules; raise a single multi-line ValueError if any fail.

        Errors are collected (not fail-fast) so an integrator sees every
        violation in one run. Rule order is deterministic: 9 (empties) first
        because subsequent rules assume non-empty inputs.
        """
        errors: list[str] = []

        if not self._signals:
            errors.append("signals[] must not be empty")
        if not self._mapping:
            errors.append("mapping[] must not be empty")
        if errors:
            raise ValueError(self._format_errors(errors))

        declared_ids = self._validate_signal_uniqueness(errors)
        self._validate_mapping_fk(declared_ids, errors)
        self._validate_no_orphan_signals(declared_ids, errors)
        self._validate_no_double_trigger(errors)
        self._validate_units(errors)

        if errors:
            raise ValueError(self._format_errors(errors))

    # --- rules ---------------------------------------------------------------

    def _validate_signal_uniqueness(self, errors: list[str]) -> set[str]:
        """Rule 1: signals[].id is unique. Returns the set of declared ids."""
        declared: set[str] = set()
        for sig in self._signals:
            sid = sig.get("id")
            if sid is None:
                continue
            if sid in declared:
                errors.append(f"Duplicate signal_id: {sid!r}")
            declared.add(sid)
        return declared

    def _validate_mapping_fk(self, declared_ids: set[str], errors: list[str]) -> None:
        """Rule 2: every mapping[].samples[].signal_id exists in signals[].id."""
        for entry in self._mapping:
            for sample in entry.samples:
                if sample.signal_id not in declared_ids:
                    errors.append(
                        f"Orphan mapping: signal_id {sample.signal_id!r} in event "
                        f"{entry.edm_event!r} not declared in signals[]"
                    )

    def _validate_no_orphan_signals(self, declared_ids: set[str], errors: list[str]) -> None:
        """Rule 3: every signals[].id is referenced by at least one mapping sample."""
        referenced: set[str] = {
            sample.signal_id for entry in self._mapping for sample in entry.samples
        }
        # Sort for deterministic error output across runs.
        for sid in sorted(declared_ids - referenced):
            errors.append(f"Orphan signal: {sid!r} declared in signals[] but never mapped")

    def _validate_no_double_trigger(self, errors: list[str]) -> None:
        """Rule 4: each signal_id maps to at most one event (double-trigger guard).

        Note: two different signal_ids mapping to the *same* edm_event (with
        different static_fields, e.g. CumulativeActiveEnergyRead IMPORT/EXPORT)
        is explicitly allowed — this rule only flags the same signal_id appearing
        in *different* events.
        """
        signal_to_events: dict[str, list[str]] = {}
        for entry in self._mapping:
            for sample in entry.samples:
                signal_to_events.setdefault(sample.signal_id, []).append(entry.edm_event)
        for sid in sorted(signal_to_events):
            unique_events = list(dict.fromkeys(signal_to_events[sid]))
            if len(unique_events) > 1:
                errors.append(f"signal_id {sid!r} mapped in multiple events: {unique_events}")

    def _validate_units(self, errors: list[str]) -> None:
        """Rule 5: every signals[].unit is a member of KNOWN_UNITS.

        Iterates in signals[] order so error messages match config-file order.
        """
        allowed_list = ", ".join(sorted(KNOWN_UNITS))
        for sig in self._signals:
            unit = sig.get("unit")
            if unit is None or unit in KNOWN_UNITS:
                continue
            sid = sig.get("id", "<no-id>")
            errors.append(
                f"Invalid unit {unit!r} on signal {sid!r}. Must be one of: {allowed_list}"
            )

    # --- formatting ----------------------------------------------------------

    @staticmethod
    def _format_errors(errors: list[str]) -> str:
        return "MappingEngine config validation failed:\n  - " + "\n  - ".join(errors)
