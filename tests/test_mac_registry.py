"""Validation boundaries for the original Mac 1.1.2 registration evidence."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from mac_compare import digest, reorder
from mac_registry import Event, Registry, Response, member, target


class MacRegistry(unittest.TestCase):
    def test_handler_lengths_and_prototype(self):
        self.assertEqual(
            member("__ZN6Player11ClientThinkEP5Event"), "Player::ClientThink"
        )
        for bad in (
            "__ZN5Player11ClientThinkEP5Event",
            "__ZN6Player10ClientThinkEP5Event",
            "__ZN6Player11ClientThinkEv",
            "__ZN6Player11ClientThinkEP5Event.eh",
        ):
            with self.assertRaises(ValueError):
                member(bad)

    def test_member_pointer(self):
        vt = (0x1020, 0x1040)
        self.assertEqual(target(0, 0, vt), (None, "null"))
        self.assertEqual(target(0x1234, 0, vt), (0x1234, "direct"))
        self.assertEqual(target(1, 0, vt), (vt[0], "vtable+0x0"))
        self.assertEqual(target(5, 0, vt), (vt[1], "vtable+0x4"))
        for word, offset in ((0, 1), (2, 4), (3, 0), (9, 0)):
            with self.assertRaises(ValueError):
                target(word, offset, vt)

    def test_adjacent_named_callback_is_not_a_slot(self):
        # Both PPC clients have a member pointer after the EmitterLoader table.
        r = object.__new__(Registry)
        raw = (0, 0, 100, 200, 300, 400, 500, 0)
        r.sections = [SimpleNamespace(address=0, size=len(raw) * 4)]
        r.module = SimpleNamespace(words=lambda addr, n: raw[addr // 4 : addr // 4 + n])
        r.code = {100, 200, 300, 400, 500}
        r.symbols = {
            "__ZN1A" + k: {v}
            for k, v in zip(
                ("9classinfoEv", "D1Ev", "D0Ev"), (100, 200, 300), strict=True
            )
        }
        r.names = {24: {"next"}}
        self.assertEqual(r.vtable("1A", 0), [100, 200, 300, 400])
        r.symbols["__ZN1AD0Ev"] = {501}
        with self.assertRaisesRegex(ValueError, "dispatch base"):
            r.vtable("1A", 0)

    def test_consume_each_response_once(self):
        event = Response("setpath", "_EV_Path", "CameraManager::SetPath", "direct")
        first = (event.event, event.method, event.dispatch)
        second = ("other", "-", "null")
        self.assertEqual(
            reorder([event, event], [first, second, first], [second[:2]]),
            [(0, "direct"), (2, "direct")],
        )
        with self.assertRaisesRegex(ValueError, "No corresponding"):
            reorder([event, event], [first])
        with self.assertRaisesRegex(ValueError, "extra"):
            reorder([event], [first, first])

    def test_event_identity_includes_metadata(self):
        a = Event("_A", "name", 1, (b"i", None, b"text"))
        b = a._replace(symbol="_B")
        self.assertEqual(digest([a, b]), digest([b, a]))
        self.assertNotEqual(digest([a]), digest([b]))
        self.assertNotEqual(digest([a]), digest([a._replace(flags=2)]))
        self.assertNotEqual(
            digest([a]), digest([a._replace(signature=(b"i", b"", b"text"))])
        )
