"""Compare VC9 switch-table targets using small i386 COFF objects."""

import sys
import unittest
from pathlib import Path
from struct import pack

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from probe_pmove import DIR32, REL32, coff

COMPILER = 0x00837809


def fixture(
    name=b"$LN7",
    *,
    value=4,
    section=1,
    ty=0,
    storage=6,
    aux=0,
    kind=DIR32,
    addend=0,
):
    code = pack("<I", addend) + b"\xc3"
    reloc = pack("<IIH", 0, 2, kind)
    symbols = (
        pack("<8sIhHBB", b"@comp.id", COMPILER, -1, 0, 3, 0)
        + pack("<8sIhHBB", b"_switch", 0, 1, 32, 2, 0)
        + pack("<8sIhHBB", name, value, section, ty, storage, aux)
        + bytes(18 * aux)
        # Symbol 2 is the target even if a later entry reuses the same name.
        + pack("<8sIhHBB", name, 0, 1, 0, 6, 0)
    )
    return (
        pack("<HHIIIHH", 0x14C, 1, 0, 60 + len(code) + len(reloc), 4 + aux, 0, 0)
        + pack("<8s6I2HI", b".text", 0, 0, len(code), 60, 60 + len(code), 0, 1, 0, 0)
        + code
        + reloc
        + symbols
        + pack("<I", 4)
    )


def compare(blob, *, resolve=True):
    return coff(blob, COMPILER, resolve_labels=resolve)[0]["_switch"]


class RendererTests(unittest.TestCase):
    def test_only_compiler_label_numbers_can_change(self):
        left, right = fixture(), fixture(b"$LN86")
        self.assertNotEqual(compare(left, resolve=False), compare(right, resolve=False))
        self.assertEqual(compare(left), compare(right))
        self.assertEqual(compare(left)[1], [(0, (6, 4), DIR32)])
        self.assertNotEqual(compare(left), compare(fixture(value=3)))
        self.assertNotEqual(compare(left), compare(fixture(storage=3)))
        self.assertNotEqual(compare(fixture(b"$LN7x")), compare(fixture(b"$LN8x")))
        self.assertNotEqual(compare(fixture(b"one")), compare(fixture(b"two")))

    def test_unexpected_label_form_fails_closed(self):
        for variation in (
            {"value": 5},
            {"section": 0},
            {"ty": 1},
            {"storage": 2},
            {"aux": 1},
            {"kind": REL32},
            {"addend": 1},
        ):
            with (
                self.subTest(variation=variation),
                self.assertRaisesRegex(ValueError, "unexpected local label"),
            ):
                compare(fixture(**variation))
