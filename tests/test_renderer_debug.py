import sys
import unittest
from pathlib import Path
from struct import pack

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from renderer_debug import (
    Procedure,
    address,
    compare,
    line_offsets,
    local,
    subsections,
    symbol_records,
)


class RendererDebug(unittest.TestCase):
    def test_records_follow_alignment_and_keep_positions(self):
        symbols = pack("<HH", 2, 6)
        data = (
            pack("<III", 4, 0xF3, 1)
            + b"x\0\0\0"
            + pack("<II", 0xF1, len(symbols))
            + symbols
        )
        self.assertEqual(
            list(subsections(data)), [(0xF3, 12, b"x"), (0xF1, 24, symbols)]
        )
        self.assertEqual(list(symbol_records(symbols)), [(6, 4, b"")])
        for bad in (data[:-1], data[:7], data[1:]):
            with self.assertRaises(ValueError):
                list(subsections(bad))
        for bad in (symbols[:-1], pack("<HH", 0, 0), pack("<HH", 3, 6)):
            with self.assertRaises(ValueError):
                list(symbol_records(bad))

    def test_section_pair_uses_original_indices(self):
        self.assertEqual(address({3: (41, 11), 7: (41, 10)}, 3), 41)
        for refs in (
            {},
            {3: (41, 11)},
            {3: (41, 11), 7: (42, 10)},
            {3: (41, 10), 7: (41, 11)},
        ):
            with self.assertRaises(ValueError):
                address(refs, 3)

    def test_locations_distinguish_register_and_offset_but_ignore_type_index(self):
        self.assertEqual(local(0x110B, pack("<iI", -12, 123) + b"x\0"), "x@bp-12")
        self.assertEqual(local(0x1106, pack("<IH", 99, 17) + b"x\0"), "x@reg17")
        self.assertEqual(local(0x1111, pack("<iIH", 8, 66, 17) + b"x\0"), "x@reg17+8")
        a = Procedure(0x1110, b"", 0, locations=["x@reg17", "x@reg17"])
        b = Procedure(0x110F, b"", 0, locations=["x@reg17", "x@bp-12"])
        self.assertEqual(
            compare(a, b)[:8], ["different", "equal", 0, 2, 2, 1, "x@reg17", "x@bp-12"]
        )
        b.calls.append(9)
        with self.assertRaises(ValueError):
            compare(a, b)

    def test_line_offsets_are_bounded_and_repeats_count(self):
        lines = pack("<6I", 0, 0, 12, 16, 3, 36) + pack("<6I", 0, 101, 0, 105, 11, 109)
        self.assertEqual(line_offsets(lines, 12), [0, 0, 11])
        for bad in (
            lines[:-8],
            lines[:-8] + pack("<II", 12, 109),
            lines[:4] + b"\x01" + lines[5:],
        ):
            with self.assertRaises(ValueError):
                line_offsets(bad, 12)
