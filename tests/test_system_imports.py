"""Short import records, decorated aliases and original jump destinations."""

import sys
import unittest
from pathlib import Path
from struct import pack

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from link_audit import Region
from pe_symbols import Import
from survey import archive_members
from system_imports import resolve, short_import

BASE, SLOT = 0x401000, 0x500000
JUMP = b"\xff\x25" + pack("<I", SLOT)


def record(kind, machine=0x14C):
    names = b"_Poll@8\0Pad.dll\0"
    return pack("<4HIIHH", 0, 0xFFFF, 0, machine, 0, len(names), 2, kind) + names


class ImportTests(unittest.TestCase):
    def test_type_selects_the_dll_lookup_key(self):
        for tag, key in ((0, 2), (4, "_Poll@8"), (8, "Poll@8"), (12, "Poll")):
            self.assertEqual(short_import(record(tag)), (("pad.dll", key), "_Poll@8"))
        self.assertIsNone(short_import(b"\x4c\x01"))
        for data in (record(16), record(0, 0x8664), record(12)[:-1]):
            with self.assertRaises(ValueError):
                short_import(data)

    def test_archive_supports_short_names_and_rejects_truncation(self):
        data = record(0)
        archive = (
            b"!<arch>\n"
            + b"Pad.dll/".ljust(48)
            + str(len(data)).encode().ljust(10)
            + b"\x60\n"
            + data
        )
        self.assertEqual(list(archive_members(archive)), [("Pad.dll", data)])
        with self.assertRaises(ValueError):
            list(archive_members(archive[:-1]))

    def check(self, code, aliases, expected=(2,)):
        return resolve(
            [Import("PAD.dll", 2, SLOT)],
            Region(BASE, code, len(code)),
            lambda _, length, offsets: length == 6 and tuple(offsets) == expected,
            {("pad.dll", 2): aliases},
        )[0]

    def test_repeated_jump_only_anchors_the_slot(self):
        symbol = {"_Poll@8"}
        self.assertEqual(
            self.check(JUMP, symbol), {"_Poll@8": BASE, "__imp__Poll@8": SLOT}
        )
        self.assertEqual(self.check(JUMP * 2, symbol), {"__imp__Poll@8": SLOT})
        with self.assertRaises(ValueError):
            self.check(JUMP, symbol, ())
        with self.assertRaises(ValueError):
            self.check(JUMP, symbol | {"_Poll@4"})
