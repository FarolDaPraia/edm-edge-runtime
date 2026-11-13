"""EE-06-F2 Modbus FormatSource unit tests."""

from __future__ import annotations

import struct

import pytest
from adapter.ingest.format.modbus import (
    DECODERS,
    ModbusFormatSource,
    ModbusSignalSpec,
    coerce_signal_specs,
    default_signal_id,
)
from adapter.ingest.transport.modbus_tcp import serialize_frame
from core.utils.value_sample import RawSignalSample

# --- F2-US2 AC2/AC3/AC5 — datatype decoder table ----------------------------


def test_decoder_table_has_5x4_entries() -> None:
    assert len(DECODERS) == 5 * 4
    for data_type in ("INT16", "UINT16", "INT32", "UINT32", "FLOAT32"):
        for word_order in ("ABCD", "CDAB", "BADC", "DCBA"):
            assert (data_type, word_order) in DECODERS


def test_uint16_decode_abcd_vs_dcba() -> None:
    # 0x0102 -> ABCD = 0x0102 ; DCBA (byte swap) = 0x0201
    assert DECODERS[("UINT16", "ABCD")]([0x0102]) == 0x0102
    assert DECODERS[("UINT16", "DCBA")]([0x0102]) == 0x0201


def test_int16_decode_signed() -> None:
    assert DECODERS[("INT16", "ABCD")]([0xFFFF]) == -1
    assert DECODERS[("INT16", "ABCD")]([0x8000]) == -32768


def test_uint32_decode_all_word_orders() -> None:
    # registers represent 0x12345678 in true big-endian (ABCD).
    regs = [0x1234, 0x5678]
    assert DECODERS[("UINT32", "ABCD")](regs) == 0x12345678
    assert DECODERS[("UINT32", "CDAB")](regs) == 0x56781234
    assert DECODERS[("UINT32", "BADC")](regs) == 0x34127856
    assert DECODERS[("UINT32", "DCBA")](regs) == 0x78563412


def test_float32_decode_known_value() -> None:
    # 15.0 in IEEE 754 = 0x41700000 = registers [0x4170, 0x0000] big-endian.
    assert DECODERS[("FLOAT32", "ABCD")]([0x4170, 0x0000]) == pytest.approx(15.0)
    # CDAB: registers swapped -> [0x0000, 0x4170] still decodes to 15.0
    assert DECODERS[("FLOAT32", "CDAB")]([0x0000, 0x4170]) == pytest.approx(15.0)


def test_int32_decode_negative() -> None:
    # -1 (two's complement) = 0xFFFFFFFF
    assert DECODERS[("INT32", "ABCD")]([0xFFFF, 0xFFFF]) == -1


# --- F2-US3 AC1/AC2 — signal_id default generation --------------------------


def test_default_signal_id_format() -> None:
    assert default_signal_id("adapter-1", "40083") == "adapter-1__40083"


def test_coerce_signal_specs_fills_default_id() -> None:
    signals = [
        {
            "vendor_signal": "40083",
            "register_type": "holding",
            "address": 40083,
            "data_type": "FLOAT32",
        }
    ]
    specs = coerce_signal_specs(signals, adapter_id="pv-01")
    assert specs[0].id == "pv-01__40083"
    assert specs[0].word_order == "ABCD"
    assert specs[0].scale_factor == 1.0


def test_coerce_signal_specs_keeps_explicit_id() -> None:
    signals = [
        {
            "id": "active_power",
            "vendor_signal": "40083",
            "register_type": "input",
            "address": 40083,
            "data_type": "FLOAT32",
            "scale_factor": 0.1,
            "word_order": "CDAB",
        }
    ]
    spec = coerce_signal_specs(signals, adapter_id="pv-01")[0]
    assert spec.id == "active_power"
    assert spec.scale_factor == 0.1
    assert spec.word_order == "CDAB"


# --- F2-US1 AC2/AC3/AC4 — frame decode -> RawSignalSample -------------------


def _spec(**kw: object) -> ModbusSignalSpec:
    defaults: dict[str, object] = {
        "id": "s1",
        "vendor_signal": "100",
        "register_type": "holding",
        "address": 100,
        "data_type": "UINT16",
        "word_order": "ABCD",
        "scale_factor": 1.0,
    }
    defaults.update(kw)
    return ModbusSignalSpec(**defaults)  # type: ignore[arg-type]


def test_parse_emits_one_sample_per_register() -> None:
    fmt = ModbusFormatSource(
        signals=[
            _spec(id="s1", vendor_signal="100", address=100),
            _spec(id="s2", vendor_signal="101", address=101),
        ],
        mapping_signal_ids=["s1", "s2"],
    )
    frame = serialize_frame(100, 2, [0x000A, 0x0014])
    samples = fmt.parse(frame)
    assert samples == [
        RawSignalSample(signal_path="100", raw_value=10, source_id="s1"),
        RawSignalSample(signal_path="101", raw_value=20, source_id="s2"),
    ]


def test_parse_applies_scale_factor() -> None:
    # F2-US3 AC4 — scale_factor multiplies decoded value.
    fmt = ModbusFormatSource(
        signals=[_spec(id="s1", vendor_signal="100", address=100, scale_factor=0.1)],
        mapping_signal_ids=["s1"],
    )
    samples = fmt.parse(serialize_frame(100, 1, [1000]))
    assert samples[0].raw_value == pytest.approx(100.0)


def test_parse_handles_float32_spanning_two_registers() -> None:
    fmt = ModbusFormatSource(
        signals=[
            _spec(id="s1", vendor_signal="200", address=200, data_type="FLOAT32"),
        ],
        mapping_signal_ids=["s1"],
    )
    frame = serialize_frame(200, 2, [0x4170, 0x0000])  # 15.0
    samples = fmt.parse(frame)
    assert len(samples) == 1
    assert samples[0].raw_value == pytest.approx(15.0)


def test_parse_skips_unknown_addresses() -> None:
    # F2 AC8 — extra registers in frame without spec are ignored.
    fmt = ModbusFormatSource(
        signals=[_spec(id="s1", vendor_signal="100", address=100)],
        mapping_signal_ids=["s1"],
    )
    frame = serialize_frame(100, 3, [0xAA, 0xBB, 0xCC])
    samples = fmt.parse(frame)
    assert len(samples) == 1
    assert samples[0].source_id == "s1"


def test_parse_truncates_when_register_count_short() -> None:
    fmt = ModbusFormatSource(
        signals=[
            _spec(id="s1", vendor_signal="100", address=100, data_type="FLOAT32"),
        ],
        mapping_signal_ids=["s1"],
    )
    # FLOAT32 needs 2 registers but frame only carries 1.
    frame = struct.pack(">HHH", 100, 1, 0x4170)
    samples = fmt.parse(frame)
    assert samples == []


# --- F2-US4 — self-consistency ---------------------------------------------


def test_validate_rejects_empty_signals() -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        ModbusFormatSource(signals=[], mapping_signal_ids=[])


def test_validate_rejects_duplicate_signal_id() -> None:
    with pytest.raises(ValueError, match="duplicate signal_id"):
        ModbusFormatSource(
            signals=[
                _spec(id="dup", address=100),
                _spec(id="dup", address=101),
            ],
            mapping_signal_ids=["dup"],
        )


def test_validate_rejects_duplicate_register_type_address() -> None:
    with pytest.raises(ValueError, match="duplicate \\(register_type, address\\)"):
        ModbusFormatSource(
            signals=[
                _spec(id="a", register_type="holding", address=100),
                _spec(id="b", register_type="holding", address=100),
            ],
            mapping_signal_ids=["a", "b"],
        )


def test_validate_allows_same_address_across_register_types() -> None:
    # F2-US4 AC2 — uniqueness is on the (register_type, address) tuple.
    ModbusFormatSource(
        signals=[
            _spec(id="a", register_type="holding", address=100),
            _spec(id="b", register_type="input", address=100),
        ],
        mapping_signal_ids=["a", "b"],
    )


def test_validate_rejects_orphan_mapping() -> None:
    with pytest.raises(ValueError, match="mapping\\[\\] references unknown"):
        ModbusFormatSource(
            signals=[_spec(id="known", address=100)],
            mapping_signal_ids=["known", "ghost"],
        )


def test_validate_rejects_orphan_signal_when_mapping_present() -> None:
    with pytest.raises(ValueError, match="signals\\[\\] entries with no mapping"):
        ModbusFormatSource(
            signals=[
                _spec(id="mapped", address=100),
                _spec(id="orphan", address=101),
            ],
            mapping_signal_ids=["mapped"],
        )


def test_validate_skips_orphan_signal_check_when_mapping_empty() -> None:
    # Useful during early development before mapping[] is provided.
    ModbusFormatSource(
        signals=[_spec(id="s1", address=100)],
        mapping_signal_ids=[],
    )
