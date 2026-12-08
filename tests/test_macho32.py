"""32-bit Intel and PowerPC nlist and indirect-symbol fixtures."""

import sys
import unittest
from pathlib import Path
from struct import pack_into

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from macho32 import Mach32


def image(order="<", *, stride=4, index=1, section_size=12):
    data = bytearray(680)

    def write(offset, fmt, *words):
        pack_into(order + fmt, data, offset, *words)

    commands = 56 + 2 * 68 + 24 + 80
    write(0, "7I", 0xFEEDFACE, 7 if order == "<" else 18, 0, 8, 3, commands, 0)
    write(28, "II", 1, 56 + 2 * 68)
    write(76, "I", 2)
    write(
        84,
        "16s16s9I",
        b"__jumps",
        b"__TEXT",
        0x1040,
        section_size,
        400,
        2,
        0,
        0,
        8,
        0,
        stride,
    )
    write(152, "16s16s9I", b"__text", b"__TEXT", 0x1000, 32, 420, 2, 0, 0, 0, 0, 0)
    write(220, "6I", 2, 24, 464, 3, 520, 40)
    write(244, "II", 11, 80)
    write(300, "II", 600, 3)
    write(464, "IBBHI", 1, 15, 2, 0, 0x1000)
    write(476, "IBBHI", 8, 1, 0, 0, 0)
    write(488, "IBBHI", 1, 0x24, 2, 0, 0x1000)
    data[520:533] = b"\0_Pmove\0_sin\0"
    write(600, "3I", index, 0x80000000, 0)
    return data


class MachTests(unittest.TestCase):
    def test_section_names_and_indirect_indices_for_both_byte_orders(self):
        for order in "<>":
            with self.subTest(order=order):
                obj = Mach32(image(order), order)
                self.assertEqual([s.name for s in obj.code()], ["_Pmove"])
                self.assertEqual(
                    [(a, stub, s.name) for a, stub, s in obj.bindings()],
                    [(0x1040, True, "_sin"), (0x1048, True, "_Pmove")],
                )

    def test_reject_invalid_indirect_section(self):
        for case in ({"stride": 0}, {"stride": 5}, {"index": 3}, {"section_size": 16}):
            with self.subTest(case=case), self.assertRaises(ValueError):
                list(Mach32(image(**case), "<").bindings())

    def test_reject_truncated_tables_and_incorrect_architecture(self):
        with self.assertRaises(ValueError):
            Mach32(image(">"), "<")
        for offset, value in ((4, 18), (32, 8), (228, 662), (232, 100), (464, 40)):
            data = image()
            pack_into("<I", data, offset, value)
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                Mach32(data, "<")
