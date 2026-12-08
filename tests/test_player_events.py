"""Small array and constructor fixtures for the 2000 and 2011 event checks."""

import sys
import unittest
from pathlib import Path
from struct import pack

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from link_audit import Region
from player_events import constructors, static_base


class EventTests(unittest.TestCase):
    def test_constructor_reads_object_name_and_relative_call(self):
        strings = Region(0x5000, b"first\0second\0last", 17)
        code = b""
        for offset, address in ((0, 0x8000), (6, 0x8100), (13, 0x8200), (99, 0x8300)):
            code += pack(
                "<BIBIBi",
                0x68,
                strings.start + offset,
                0xB9,
                address,
                0xE8,
                0x3000 - (0x4000 + len(code) + 15),
            )
        calls = constructors(Region(0x4000, code, len(code)), strings)
        self.assertEqual(
            calls, {0x8000: {("first", 0x3000)}, 0x8100: {("second", 0x3000)}}
        )

    def test_location_is_independent_of_callback_addresses(self):
        fields = {0: "?EV_A@@", 4: "?Foo@@", 8: "?EV_B@@", 12: "?Bar@@"}
        declarations = {"EV_A": {"a"}, "EV_B": {"b"}}
        calls = {1: {("a", 5)}, 2: {("b", 5)}}

        def locate(raw):
            return static_base(
                fields, declarations, calls, Region(0x4000, raw, len(raw))
            )

        target = pack("<6I", 1, 123, 2, 456, 0, 0)
        reverse = pack("<6I", 2, 123, 1, 456, 0, 0)
        self.assertEqual(locate(reverse + target), 0x4000 + len(reverse))
        self.assertEqual(locate(pack("<6I", 1, 11, 2, 22, 0, 0)), 0x4000)
        for bad in (reverse, target * 2, target[:-1], b"\0" + target):
            with self.assertRaises(ValueError):
                locate(bad)
        calls[1].add(("c", 5))
        with self.assertRaises(ValueError):
            locate(target)
