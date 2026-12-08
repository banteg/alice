"""Small 32-bit MSVC RTTI graph with a cycle from a base back to its hierarchy."""

import sys
import unittest
from pathlib import Path
from struct import pack, pack_into

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from link_audit import Contribution, Region, Symbol, anchors
from vtables import Block, locate

TEXT, DATA, CONST = 0x1000, 0x2000, 0x3000
TYPE, BASE, ARRAY, TREE, ROOT = (f"??_R{i}X" for i in range(5))
TABLE = "??_7X@@6B@"


class TableTests(unittest.TestCase):
    def setUp(self):
        self.blocks = {
            TYPE: Block(0, bytes(8) + b".?AVX@@\0", ((0, "??_7type_info@@6B@"),)),
            BASE: Block(0, bytes(28), ((0, TYPE), (24, TREE))),
            ARRAY: Block(0, bytes(5), ((0, BASE),)),
            TREE: Block(0, pack("<IIII", 0, 0, 1, 0), ((12, ARRAY),)),
            ROOT: Block(0, bytes(20), ((12, TYPE), (16, TREE))),
            TABLE: Block(4, bytes(12), ((0, ROOT), (4, "a"), (8, "b"))),
        }
        self.data = bytearray(self.blocks[TYPE].data)
        pack_into("<I", self.data, 0, CONST + 120)
        self.raw = bytearray(128)
        pack_into("<I", self.raw, 0, DATA)  # base
        pack_into("<I", self.raw, 24, CONST + 40)
        pack_into("<I", self.raw, 32, CONST)  # base array
        pack_into("<IIII", self.raw, 40, 0, 0, 1, CONST + 32)
        pack_into("<II", self.raw, 76, DATA, CONST + 40)  # locator at 64
        pack_into("<III", self.raw, 88, CONST + 64, TEXT, TEXT + 12)
        self.fixups = {CONST + i for i in (0, 24, 32, 52, 76, 80, 88, 92, 96)}
        self.fixups.add(DATA)

    def locate(self):
        def fixups(start, n, offsets):
            return (
                sorted(p - start for p in self.fixups if start <= p < start + n)
                == offsets
            )

        parts = {
            b".text": Region(TEXT, bytes(16), 16),
            b".data": Region(DATA, bytes(self.data), len(self.data)),
            b".rdata": Region(CONST, bytes(self.raw), len(self.raw)),
        }
        return locate(self.blocks, parts, fixups)

    def test_follow_cycle_and_slot_order(self):
        info, methods, tables = self.locate()
        self.assertEqual(info[TABLE], CONST + 92)
        self.assertEqual(info[BASE], CONST)
        self.assertEqual(methods, {"a": TEXT, "b": TEXT + 12})
        self.assertEqual(tables[TABLE][-1], list(methods.items()))

    def test_corrupt_hierarchy(self):
        self.raw[48] = 2
        with self.assertRaisesRegex(ValueError, "bytes"):
            self.locate()

    def test_wrong_descriptor_in_graph(self):
        self.raw[0] ^= 4
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            self.locate()

    def test_nonunique_descriptor(self):
        self.data.extend(self.data)
        with self.assertRaisesRegex(ValueError, "one location"):
            self.locate()

    def test_missing_and_extra_fixup(self):
        for off in (92, 68):
            self.fixups.symmetric_difference_update([CONST + off])
            with self.assertRaisesRegex(ValueError, "fixups"):
                self.locate()
            self.fixups.symmetric_difference_update([CONST + off])

    def test_slot_outside_text(self):
        pack_into("<I", self.raw, 96, DATA)
        with self.assertRaisesRegex(ValueError, "Invalid method"):
            self.locate()

    def test_extra_slot(self):
        pack_into("<I", self.raw, 100, TEXT)
        with self.assertRaisesRegex(ValueError, "Extra method"):
            self.locate()

    def test_method_must_agree_with_code_search(self):
        body = Contribution("X", 1, Symbol("a", 0, 1, 32, 2), b"\xc3", [])
        _, methods, _ = self.locate()
        with self.assertRaisesRegex(ValueError, "disagrees"):
            anchors([(body, TEXT + 2)], {}, methods)
