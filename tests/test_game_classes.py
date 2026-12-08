"""Synthetic ClassDef calls, with absolute addresses and relative targets."""

import sys
import unittest
from pathlib import Path
from struct import pack

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from game_classes import Definition, registrations, reject_missing_classes
from link_audit import Contribution, Region, Symbol

TEXT, DATA, STRINGS = 0x1000, 0x2000, 0x3000


class ClassTests(unittest.TestCase):
    def test_demo_alias_needs_another_body_covering_the_same_bytes(self):
        def member(name):
            return Contribution("a.cpp", 1, Symbol(name, 0, 1, 32, 2), b"\xc3", [])

        missing = member("?Archive@RageBox@@UAEXAAVArchiver@@@Z")
        other = member("?Archive@WeaponPickup@@UAEXAAVArchiver@@@Z")
        unrelated = member("?Process@@YAXPAVRageBox@@@Z")
        valid = [(other, TEXT), (unrelated, TEXT + 1)]
        kept, rejected = reject_missing_classes([*valid, (missing, TEXT)])
        self.assertEqual(kept, valid)
        self.assertEqual(
            list(rejected.values()), [["RageBox", "0x00001000", 1, other.entry.name]]
        )
        with self.assertRaisesRegex(ValueError, "Unexpected unique"):
            reject_missing_classes([(missing, TEXT), (other, TEXT + 1)])

    def read(
        self,
        *,
        size=40,
        alias=0,
        factory=TEXT,
        table=DATA,
        info=DATA + 16,
        target=TEXT,
        wrong_fixups=False,
        fixed_base=False,
    ):
        code = bytearray()
        fixups = set()

        def pointer(value, opcode=0x68):
            fixups.add(TEXT + len(code) + 1)
            code.extend(pack("<BI", opcode, value))

        code.extend(pack("<Bb", 0x6A, size) if size < 128 else pack("<BI", 0x68, size))
        pointer(factory)
        pointer(table)
        pointer(STRINGS)
        if alias:
            pointer(alias)
        else:
            code.extend(b"\x6a\0")
        pointer(STRINGS + 6)
        pointer(info, 0xB9)
        code.extend(pack("<Bi", 0xE8, target - (TEXT + len(code) + 5)))
        if wrong_fixups:
            fixups.add(TEXT + 1)
        strings = b"Class\0Child\0spawn\0"
        return registrations(
            Region(TEXT, bytes(code), len(code)),
            Region(DATA, bytes(8), 24),
            Region(STRINGS, strings, len(strings)),
            None if fixed_base else fixups,
            TEXT,
        )

    def test_null_id_and_zero_terminated_names(self):
        entry = self.read()["Child"]
        self.assertEqual(entry.definition, Definition("Class", None, 40))
        self.assertEqual(
            (entry.table, entry.info, entry.factory), (DATA, DATA + 16, TEXT)
        )
        self.assertEqual(
            self.read(size=604, alias=STRINGS + 12)["Child"].definition,
            Definition("Class", "spawn", 604),
        )

    def test_different_constructor_is_skipped(self):
        self.assertEqual(self.read(target=TEXT + 1), {})

    def test_fixed_base_still_checks_addresses(self):
        self.assertEqual(self.read(fixed_base=True), self.read())
        with self.assertRaises(ValueError):
            self.read(fixed_base=True, info=DATA + 20)

    def test_reject_invalid_addresses_sizes_and_fixups(self):
        for kwargs in (
            {"size": -4},
            {"table": DATA + 2},
            {"info": DATA + 20},
            {"factory": TEXT - 1},
            {"alias": STRINGS - 1},
            {"wrong_fixups": True},
        ):
            with self.subTest(**kwargs), self.assertRaises(ValueError):
                self.read(**kwargs)
