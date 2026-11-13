"""ModbusFormatSource (EE-06-F2).

Decodes the EE-06 wire-format frame produced by ModbusTcpTransport into
``RawSignalSample`` objects, applying ``data_type``, ``word_order`` and
``scale_factor`` per signal.

Refs:
- EE-06-F2-US1 Frame decode + RawSignalSample output
- EE-06-F2-US2 Decoder lookup table (5 data_types x 4 word_orders)
- EE-06-F2-US3 signal_id default-generation + scale_factor
- EE-06-F2-US4 Self-consistency validation
"""

from __future__ import annotations

import struct
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from core.utils.value_sample import RawSignalSample

from adapter.ingest.format.base import FormatSource
from adapter.ingest.transport.modbus_tcp import parse_frame_header

RegisterType = Literal["holding", "input"]
WordOrder = Literal["ABCD", "CDAB", "BADC", "DCBA"]
DataType = Literal["INT16", "UINT16", "INT32", "UINT32", "FLOAT32"]


@dataclass(frozen=True)
class ModbusSignalSpec:
    """One row of ``signals[]`` after Pydantic-validation (F4-US2 produces it)."""

    id: str
    vendor_signal: str
    register_type: RegisterType
    address: int
    data_type: DataType
    word_order: WordOrder = "ABCD"
    scale_factor: float = 1.0


# F2-US2 AC2 — supported data types, in big-endian struct format codes.
_TYPE_FORMAT: dict[str, tuple[str, int]] = {
    "INT16": (">h", 1),
    "UINT16": (">H", 1),
    "INT32": (">i", 2),
    "UINT32": (">I", 2),
    "FLOAT32": (">f", 2),
}

# Byte permutations indexed by word_order. Each tuple lists the source-byte
# index for every output position. Big-endian register payload comes in as
# (b0, b1) for 16-bit and (b0, b1, b2, b3) for 32-bit.
_BYTE_ORDER_1: dict[str, tuple[int, ...]] = {
    "ABCD": (0, 1),
    "CDAB": (0, 1),
    "BADC": (1, 0),
    "DCBA": (1, 0),
}
_BYTE_ORDER_2: dict[str, tuple[int, ...]] = {
    "ABCD": (0, 1, 2, 3),
    "CDAB": (2, 3, 0, 1),
    "BADC": (1, 0, 3, 2),
    "DCBA": (3, 2, 1, 0),
}


def _make_decoder(
    fmt: str, register_count: int, word_order: str
) -> Callable[[list[int]], int | float]:
    permutation = _BYTE_ORDER_1[word_order] if register_count == 1 else _BYTE_ORDER_2[word_order]

    def _decode(registers: list[int]) -> int | float:
        be_payload = struct.pack(f">{register_count}H", *registers[:register_count])
        reordered = bytes(be_payload[i] for i in permutation)
        return struct.unpack(fmt, reordered)[0]

    return _decode


# F2-US2 AC3 — pure lookup table {(data_type, word_order): decode_fn}, no if/else.
DECODERS: dict[tuple[str, str], Callable[[list[int]], int | float]] = {
    (data_type, word_order): _make_decoder(fmt, register_count, word_order)
    for data_type, (fmt, register_count) in _TYPE_FORMAT.items()
    for word_order in ("ABCD", "CDAB", "BADC", "DCBA")
}


def default_signal_id(adapter_id: str, vendor_signal: str) -> str:
    """F2-US3 AC1 — Default-Generierung ``{adapter_id}__{vendor_signal}``."""
    return f"{adapter_id}__{vendor_signal}"


@dataclass
class ModbusFormatSource(FormatSource):
    """Format-side decoder. Stateless except for the signal table."""

    signals: list[ModbusSignalSpec]
    mapping_signal_ids: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.validate_self_consistency()
        # Index by address for O(1) frame decode (F2-US3 AC4 dict lookup).
        self._by_address: dict[int, ModbusSignalSpec] = {s.address: s for s in self.signals}

    def parse(self, raw: bytes) -> list[RawSignalSample]:  # type: ignore[override]
        """Decode one wire-format frame into one RawSignalSample per matching register."""
        address, count = parse_frame_header(raw)
        registers = list(struct.unpack_from(f">{count}H", raw, 4))
        samples: list[RawSignalSample] = []
        for offset in range(count):
            spec = self._by_address.get(address + offset)
            if spec is None:
                continue  # F2 AC8 — unknown register surfaced via Monitoring (post-MVP wiring)
            register_count = _TYPE_FORMAT[spec.data_type][1]
            if offset + register_count > count:
                continue  # truncated; covered by F3 partial-response handling
            decoder = DECODERS[(spec.data_type, spec.word_order)]
            decoded = decoder(registers[offset : offset + register_count])
            samples.append(
                RawSignalSample(
                    signal_path=spec.vendor_signal,
                    raw_value=decoded * spec.scale_factor,
                    source_id=spec.id,
                )
            )
        return samples

    def validate_self_consistency(self) -> None:
        """F2-US4 + F4-US2 AC9 — start-time validation of signals[] / mapping[].

        Enforces:
        - signals[] is non-empty (AC5)
        - signal_id uniqueness (AC2)
        - (register_type, address) uniqueness — frame disambiguation prerequisite
        - bidirectional join: every mapping signal_id has a signal,
          every signal has at least one mapping (AC3, AC4)
        """
        if not self.signals:
            raise ValueError("signals[] must not be empty")

        signal_ids: list[str] = [s.id for s in self.signals]
        duplicates = sorted({sid for sid in signal_ids if signal_ids.count(sid) > 1})
        if duplicates:
            raise ValueError(f"duplicate signal_id(s) in signals[]: {duplicates}")

        addr_pairs = [(s.register_type, s.address) for s in self.signals]
        addr_dups = sorted({p for p in addr_pairs if addr_pairs.count(p) > 1})
        if addr_dups:
            raise ValueError(f"duplicate (register_type, address) tuples in signals[]: {addr_dups}")

        signal_id_set = set(signal_ids)
        mapping_id_set = set(self.mapping_signal_ids)
        orphans_mapping = sorted(mapping_id_set - signal_id_set)
        if orphans_mapping:
            raise ValueError(f"mapping[] references unknown signal_id(s): {orphans_mapping}")
        orphans_signal = sorted(signal_id_set - mapping_id_set)
        if self.mapping_signal_ids and orphans_signal:
            raise ValueError(f"signals[] entries with no mapping[] reference: {orphans_signal}")


def coerce_signal_specs(
    signals: list[dict[str, Any]],
    *,
    adapter_id: str,
) -> list[ModbusSignalSpec]:
    """Normalize raw config dicts into ``ModbusSignalSpec`` instances.

    - Fills ``id`` via :func:`default_signal_id` when missing (F2-US3 AC1/AC2).
    - Treats ``vendor_signal`` as the canonical join anchor.
    """
    coerced: list[ModbusSignalSpec] = []
    for entry in signals:
        vendor_signal = str(entry["vendor_signal"])
        signal_id = entry.get("id") or default_signal_id(adapter_id, vendor_signal)
        coerced.append(
            ModbusSignalSpec(
                id=signal_id,
                vendor_signal=vendor_signal,
                register_type=entry["register_type"],
                address=int(entry["address"]),
                data_type=entry["data_type"],
                word_order=entry.get("word_order", "ABCD"),
                scale_factor=float(entry.get("scale_factor", 1.0)),
            )
        )
    return coerced
