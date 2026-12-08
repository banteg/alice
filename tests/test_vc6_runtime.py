"""Checks for evidence from the 2000 string exports."""

import sys
import unittest
from hashlib import sha256
from pathlib import Path
from struct import pack

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from link_audit import Contribution, Reference, Region, Symbol
from probe_pmove import REL32
from vc6_runtime import NEW, Shape, crosscheck, entries

BASE = 0x400000
JUMP = b"\xe8" + bytes(4) + b"\xc3"


def jump(offset, address):
    return b"\xe8" + pack("<i", address - offset - 5) + b"\xc3"


def region(raw):
    return Region(BASE, raw, len(raw))


def fixups(start, size, offsets):
    return not offsets


class ShapeTests(unittest.TestCase):
    def test_repeated_wrapper_requires_unique_destination(self):
        shape = Shape(6, (1,), (), sha256(JUMP).hexdigest())
        image = region(jump(0, 12) + jump(6, 13) + b"\xc3\xc3")
        self.assertEqual(
            shape.check(image, BASE, fixups, BASE + 12), ((BASE + 12,), ())
        )
        for delegate in (None, BASE + 13, BASE + 14):
            with self.subTest(delegate=delegate), self.assertRaises(ValueError):
                shape.check(image, BASE, fixups, delegate)
        equal = region(jump(0, 12) + jump(6, 12) + b"\xc3")
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            shape.check(equal, BASE, fixups, BASE + 12)

    def test_fixups_and_fixed_bytes_both_required(self):
        shape = Shape(6, (), (1,), sha256(b"\xb8" + bytes(4) + b"\xc3").hexdigest())
        raw = b"\xb8" + pack("<I", BASE + 76) + b"\xc3"

        def valid(start, size, offsets):
            return offsets == [1]

        self.assertEqual(shape.check(region(raw), BASE, valid), ((), (BASE + 76,)))
        with self.assertRaisesRegex(ValueError, "fixups"):
            shape.check(region(raw), BASE, fixups)
        with self.assertRaisesRegex(ValueError, "instructions"):
            shape.check(region(raw[:-1] + b"\xcc"), BASE, valid)

    def test_caller_count_uses_distinct_addresses(self):
        body = Contribution(
            "str.cpp",
            1,
            Symbol("str", 0, 1, 32, 2),
            JUMP,
            [Reference(1, REL32, Symbol(NEW, 0, 0, 32, 2))],
        )
        helper = b"\x50\x58\xc3"
        patterns = {
            NEW: Shape(6, (1,), (), sha256(JUMP).hexdigest()),
            "__nh_malloc": Shape(3, (), (), sha256(helper).hexdigest()),
        }
        image = region(jump(0, 12) + jump(6, 12) + jump(12, 18) + helper)
        a, b = (body, BASE), (body, BASE + 6)
        result = entries([a, b], image, fixups, patterns)
        self.assertEqual(result[NEW][0], BASE + 12)
        with self.assertRaisesRegex(ValueError, "Insufficient"):
            entries([a, a], image, fixups, patterns)
        conflict = region(jump(0, 12) + jump(6, 18) + jump(12, 18) + helper)
        with self.assertRaisesRegex(ValueError, "conflicting"):
            entries([a, b], conflict, fixups, patterns)

    def test_consistent_shared_helpers(self):
        targets = {
            "_sprintf": (1, 2),
            "_vsprintf": (1, 2),
            "_tolower": (3, 4, 5),
            "_toupper": (3, 6, 5),
            "_free": (3, 7, 8, 5, 5),
        }
        found = {s: (0, "", (), v, (99,)) for s, v in targets.items()}
        crosscheck(found)
        for name, original in found.items():
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(ValueError, "Inconsistent"),
            ):
                crosscheck({**found, name: (0, "", (), (55, *original[3][1:]), (99,))})
