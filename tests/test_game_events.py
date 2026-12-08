"""Initializer, data and dispatch checks without original game files."""

import sys
import unittest
from pathlib import Path
from struct import pack

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from game_events import (
    ResponseTable,
    decode_stores,
    destinations,
    event_name,
    table_words,
    verify_callback,
)
from link_audit import Region
from probe_pmove import u32

TEXT, DATA = 0x1000, 0x2000


class ResponseTests(unittest.TestCase):
    def setUp(self):
        # Event pointer in .data, handler and terminator installed at startup.
        self.code = (
            b"\xc7\x05"
            + pack("<II", DATA + 4, TEXT + 30)
            + b"\x33\xc0\xa3"
            + pack("<I", DATA + 12)
            + b"\xa3"
            + pack("<I", DATA + 8)
            + b"\xc3"
        )
        self.fixups = {DATA, TEXT + 2, TEXT + 6, TEXT + 13, TEXT + 18}
        self.table = ResponseTable(16, {0: "event"}, {4: "method", 8: 0, 12: 0})

    def read(self, extra=b""):
        text = Region(TEXT, self.code, len(self.code))
        data = Region(DATA, pack("<I", 0x3450) + extra, 16)
        return table_words(
            text, data, self.fixups, destinations(text, self.fixups), self.table, DATA
        )

    def test_static_event_runtime_handler_and_reordered_stores(self):
        fields, entry = self.read()
        self.assertEqual(entry, (TEXT, TEXT + len(self.code)))
        self.assertEqual(fields, {0: 0x3450, 4: TEXT + 30, 8: 0, 12: 0})

    def test_fixed_base_store_index_and_duplicate(self):
        self.fixups = None
        self.assertEqual(self.read()[0][4], TEXT + 30)
        self.code += self.code
        with self.assertRaisesRegex(ValueError, "competing stores"):
            self.read()

    def test_event_declaration_names(self):
        self.assertEqual(event_name("?EV_Remove@@3VEvent@@A"), "EV_Remove")
        self.assertEqual(
            event_name("?W_ClosePressed@UIFloatingWindow@@2VEvent@@A"),
            "UIFloatingWindow::W_ClosePressed",
        )

    def test_every_absolute_pointer_requires_a_fixup(self):
        for fixup in list(self.fixups):
            with self.subTest(fixup=fixup), self.assertRaises(ValueError):
                self.fixups.remove(fixup)
                try:
                    self.read()
                finally:
                    self.fixups.add(fixup)

    def test_initially_nonzero_tail_and_competing_stores(self):
        with self.assertRaisesRegex(ValueError, "zero word"):
            self.read(b"\x01")
        self.fixups.add(TEXT + len(self.code) + 1)
        self.code += b"\xa3" + pack("<I", DATA + 4)
        with self.assertRaisesRegex(ValueError, "competing"):
            self.read()

    def test_constant_in_eax_and_unknown_sequences(self):
        store = b"\xa3" + pack("<I", 4)
        init = b"\xb8" + pack("<I", TEXT) + store
        code = init + b"\xc3"
        self.assertEqual(
            decode_stores(code, 0, lambda i, _: u32(code, i)), ({4: TEXT}, len(code))
        )
        for bad in (store, init, init + store, b"\x90\xc3"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                decode_stores(bad, 0, lambda i, _, bad=bad: u32(bad, i))

    def test_dispatch_requires_the_same_slot_and_known_address(self):
        short = b"\x8b\x01\xff\x60\x14"
        full = b"\x8b\x01\xff\xa0\x0c\x01\x00\x00"
        text = Region(TEXT, short + full, len(short) + len(full))
        methods = {"??_9A": short, "??_9B": full}

        def check(name, address):
            return verify_callback(name, address, {"?Do@A@@": {TEXT}}, methods, text)

        self.assertEqual(check("??_9A", TEXT), ("vtable+0x14", "thunk"))
        self.assertEqual(check("??_9B", TEXT + 5), ("vtable+0x10c", "thunk"))
        self.assertEqual(check("?Do@A@@", TEXT), ("A::Do", "located"))
        self.assertEqual(check("?Do@B@@", TEXT), ("B::Do", "observed"))
        self.assertEqual(check(None, 0), ("-", "null"))
        for name, addr in (
            ("??_9B", TEXT),
            ("?Do@A@@", TEXT + 1),
            ("?Do@B@@", 0),
            (None, TEXT),
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                check(name, addr)
