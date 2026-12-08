"""Small 32-bit virtual tables with and without compiler type records."""

import sys
import unittest
from pathlib import Path
from struct import pack, pack_into

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from link_audit import Contribution, Reference, Region, Symbol, anchors
from probe_pmove import DIR32, REL32
from vtables import (
    Block,
    Table,
    check_edges,
    factory_store,
    locate,
    locate_registered,
    pointer_store,
)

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
        self.assertEqual(tables[TABLE].slots, list(methods.items()))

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


class TableBoundaryTests(unittest.TestCase):
    NEXT = "??_7Other@@6B@"

    def setUp(self):
        self.blocks = {self.NEXT: Block(0, bytes(4), ((0, "other"),))}
        self.tables = {TABLE: Table(CONST, [("first", TEXT)], "open")}
        self.code = bytearray(80)
        self.fixups = {CONST + 4}
        self.body = self.store(32, b"\xc7\x46\x38")

    def store(self, start, prefix, name=NEXT, addend=0):
        symbol = Symbol("ctor", 0, 1, 32, 2)
        ref = Reference(len(prefix), DIR32, Symbol(name, 0, 0, 0, 2))
        code = prefix + pack("<I", addend) + b"\xc3"
        self.code[start : start + len(code)] = code
        pack_into("<I", self.code, start + ref.offset, CONST + 4)
        self.fixups.add(TEXT + start + ref.offset)
        return Contribution("a.cpp", 1, symbol, code, [ref])

    def edge(self, located=None, repeated=()):
        parts = {
            b".text": Region(TEXT, bytes(self.code), len(self.code)),
            b".rdata": Region(CONST, pack("<II", TEXT, TEXT + 4), 8),
        }

        def fixups(start, n, offsets):
            return (
                sorted(p - start for p in self.fixups if start <= p < start + n)
                == offsets
            )

        if located is None:
            located = [(self.body, TEXT + 32)]
        (row,) = check_edges(self.blocks, self.tables, parts, located, repeated, fixups)
        self.assertEqual(self.tables[TABLE].slots, [("first", TEXT)])
        return row[3:]

    def test_next_pointer_has_its_own_store(self):
        self.assertEqual(self.edge(), ["store", "0x00001023", self.NEXT])

    def test_repeated_body_keeps_all_names_and_all_sites(self):
        second = "??_7Specialization@@6B@"
        self.blocks[second] = self.blocks[self.NEXT]
        other = self.store(48, b"\xc7\x46\x38", second)
        self.store(64, b"\xc7\x46\x38")
        self.assertEqual(
            self.edge([], [self.body, other]),
            ["repeated", "0x00001023 0x00001033 0x00001043", self.NEXT + " " + second],
        )

    def test_different_code_or_fixups_leave_end_open(self):
        self.code[39] ^= 1
        self.assertEqual(self.edge(), ["open", "-", "-"])
        self.code[39] ^= 1
        self.fixups.remove(TEXT + 35)
        self.assertEqual(self.edge(), ["open", "-", "-"])

    def test_adjacent_table_must_have_fixup(self):
        self.fixups.remove(CONST + 4)
        with self.assertRaisesRegex(ValueError, "fixups"):
            self.edge()

    def test_only_object_stores_with_zero_addend(self):
        for prefix, addend, ok in (
            (b"\xc7\x00", 0, True),
            (b"\xc7\x85\x04\x03\x00\x00", 0, True),
            (b"\xc7\x00", 4, False),
            (b"\xc7\xc0", 0, False),
            (b"\xc7\x05", 0, False),
            (b"\xc7\x44\x24\x08", 0, False),
            (b"\xb8", 0, False),
        ):
            with self.subTest(prefix=prefix, addend=addend):
                body = self.store(8, prefix, addend=addend)
                self.assertEqual(pointer_store(body, body.refs[0]), ok)


class RegisteredTableTests(unittest.TestCase):
    def setUp(self):
        self.classes = {"X": DATA, "Y": DATA + 64}
        self.blocks = {
            f"??_7{name}@@6B@": Block(
                0,
                bytes(8),
                ((0, f"?classinfo@{name}@@UAEPAVClassDef@@XZ"), (4, "shared")),
            )
            for name in self.classes
        }
        self.text = bytearray(64)
        for off, address in zip((0, 16), self.classes.values(), strict=True):
            pack_into("<BIB", self.text, off, 0xB8, address, 0xC3)
        self.raw = bytearray(pack("<6I", TEXT, TEXT + 32, TEXT + 16, TEXT + 32, 0, 0))
        self.fixups = {TEXT + 1, TEXT + 17, CONST, CONST + 4, CONST + 8, CONST + 12}

    def locate(self, disambiguate=None):
        def fixups(start, n, offsets):
            return (
                sorted(p - start for p in self.fixups if start <= p < start + n)
                == offsets
            )

        parts = {
            b".text": Region(TEXT, bytes(self.text), len(self.text)),
            b".rdata": Region(CONST, bytes(self.raw), len(self.raw)),
        }
        return locate_registered(self.blocks, parts, fixups, self.classes, disambiguate)

    def test_shared_method_and_adjacent_tables(self):
        info, methods, tables = self.locate()
        self.assertEqual(info[TABLE], CONST)
        self.assertEqual(methods["shared"], TEXT + 32)
        self.assertEqual(tables[TABLE].boundary, "getter")
        self.assertEqual(tables["??_7Y@@6B@"].boundary, "noncode")

    def test_open_boundary_does_not_extend_table(self):
        pack_into("<I", self.raw, 16, TEXT + 40)
        _, _, tables = self.locate()
        self.assertEqual(tables["??_7Y@@6B@"].boundary, "open")
        self.assertEqual(len(tables["??_7Y@@6B@"].slots), 2)

    def test_inherited_getter_is_not_a_unique_table(self):
        pack_into("<I", self.raw, 16, TEXT)
        self.fixups.add(CONST + 16)
        info, methods, tables = self.locate()
        self.assertNotIn(TABLE, info)
        self.assertNotIn(self.blocks[TABLE].fields[0][1], methods)
        self.assertEqual(tables[TABLE].references, 2)
        self.assertEqual(tables[TABLE].slots, [])

    def test_different_addresses_for_shared_method(self):
        pack_into("<I", self.raw, 12, TEXT + 40)
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            self.locate()

    def test_shared_getter_requires_consistent_store(self):
        pack_into("<I", self.raw, 16, TEXT)
        self.fixups.add(CONST + 16)
        _, _, tables = self.locate(lambda name: (CONST, TEXT + 36))
        self.assertEqual(tables[TABLE].store, TEXT + 36)
        self.assertEqual(tables[TABLE].references, 2)
        self.assertEqual(tables[TABLE].address, CONST)
        with self.assertRaisesRegex(ValueError, "Factory and classinfo"):
            self.locate(lambda name: (CONST + 8, TEXT + 36))

    def test_missing_getter_fixup(self):
        self.fixups.remove(TEXT + 1)
        with self.assertRaisesRegex(ValueError, "classinfo fixups"):
            self.locate()

    def test_missing_table_fixup(self):
        self.fixups.remove(CONST + 4)
        with self.assertRaisesRegex(ValueError, "record fixups"):
            self.locate()

    def test_overlapping_tables(self):
        fields = self.blocks[TABLE].fields + ((8, "extra"),)
        self.blocks[TABLE] = Block(0, bytes(12), fields)
        with self.assertRaisesRegex(ValueError, "overlaps"):
            self.locate()

    def test_misplaced_classinfo(self):
        fields = ((0, "other"), (4, self.blocks[TABLE].fields[0][1]))
        self.blocks[TABLE] = Block(0, bytes(8), fields)
        with self.assertRaisesRegex(ValueError, "slot layout"):
            self.locate()


class FactoryStoreTests(unittest.TestCase):
    FACTORY = "?_newInstance@X@@SAPAVClass@@XZ"
    CTOR = "??0X@@QAE@XZ"

    def setUp(self):
        self.raw = bytearray(32)
        self.definitions = {}
        self.fixups = set()
        self.body(self.FACTORY, 0, b"\xe8", REL32, self.CTOR, 11)
        self.body(self.CTOR, 16, b"\xc7\x00", DIR32, TABLE, CONST)

    def body(self, name, pos, prefix, kind, target, value):
        sym = Symbol(name, 0, 1, 32, 2)
        ref = Reference(len(prefix), kind, Symbol(target, 0, 0, 0, 2))
        code = prefix + bytes(4) + b"\xc3"
        self.definitions[name] = [Contribution("x.cpp", 1, sym, code, [ref])]
        self.raw[pos : pos + len(code)] = code
        pack_into("<I", self.raw, pos + ref.offset, value)
        if kind == DIR32:
            self.fixups.add(TEXT + pos + ref.offset)

    def trace(self):
        def check(start, size, offsets):
            return (
                sorted(p - start for p in self.fixups if start <= p < start + size)
                == offsets
            )

        return factory_store(
            "X",
            TEXT,
            self.definitions,
            Region(TEXT, bytes(self.raw), len(self.raw)),
            anchors([], {}),
            check,
        )

    def test_follow_direct_constructor_and_exclude_both_bodies(self):
        self.assertEqual(
            self.trace(), (CONST, TEXT + 18, {(TEXT, TEXT + 6), (TEXT + 16, TEXT + 23)})
        )

    def test_write_in_factory(self):
        self.body(self.FACTORY, 0, b"\xc7\x45\0", DIR32, TABLE, CONST)
        self.assertEqual(self.trace(), (CONST, TEXT + 3, {(TEXT, TEXT + 8)}))

    def test_reject_changed_fixed_code(self):
        self.raw[22] ^= 1
        with self.assertRaisesRegex(ValueError, "different"):
            self.trace()

    def test_reject_non_store_and_addend(self):
        self.body(self.CTOR, 16, b"\x90\xb8", DIR32, TABLE, CONST)
        with self.assertRaisesRegex(ValueError, "Missing direct"):
            self.trace()
        self.body(self.CTOR, 16, b"\xc7\x00", DIR32, TABLE, CONST)
        ctor = self.definitions[self.CTOR][0]
        ctor.code = ctor.code[:2] + pack("<I", 4) + ctor.code[6:]
        with self.assertRaisesRegex(ValueError, "Missing direct"):
            self.trace()

    def test_reject_missing_fixup(self):
        self.fixups.clear()
        with self.assertRaisesRegex(ValueError, "fixups"):
            self.trace()
