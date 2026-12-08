"""Controller startup evidence and 2011 event model boundaries."""

import sys
import unittest
from pathlib import Path
from struct import pack

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from link_audit import Contribution, Reference, Region, Symbol
from probe_pmove import DIR32
from replay_xinput import JOY1, Pad, expected, left, right
from xinput import STATE, state_address

CODE, DATA = 0x400000, 0x500000


def state(offsets=(0, 4, 8, 12), targets=(0, 4, 8, 12), initial=bytes(16)):
    def stores(addends):
        return b"".join(b"\xa3" + pack("<I", i) for i in addends)

    prev = Symbol(STATE, 0, 2, 0, 3)
    entry = Symbol("init", 0, 1, 32, 3)
    code = stores(offsets)
    body = Contribution(
        "win_input.c",
        1,
        entry,
        code,
        [Reference(i + 1, DIR32, prev) for i in range(0, len(code), 5)],
    )
    parts = {
        b".text": Region(CODE, stores(DATA + i for i in targets), len(code)),
        b".data": Region(DATA, initial, 16),
    }
    return state_address(body, CODE, parts)


class InputTests(unittest.TestCase):
    def test_all_four_controller_words_must_share_a_base(self):
        self.assertEqual(state(), DATA)
        for variant in (
            {"targets": (0, 4, 12, 8)},
            {"offsets": (0, 4, 8)},
            {"offsets": (0, 8, 4, 12), "targets": (0, 8, 4, 12)},
            {"initial": b"x" + bytes(15)},
        ):
            with self.subTest(variant=variant), self.assertRaises(ValueError):
                state(**variant)

    def test_dead_zones_and_clamping(self):
        self.assertEqual([left(n) for n in (-7850, -7849, 7849, 7850)], [-1, 0, 0, 1])
        self.assertEqual(right(8689, 0), (0, 0))
        self.assertEqual(right(0, 8690), (0, -1))
        self.assertEqual(right(0, -32768), (0, 24078))
        self.assertEqual(right(-32768, 32767), (-17025, -17025))

    def test_cancel_chord_retains_ordinary_buttons(self):
        pressed = Pad(0x3000)
        self.assertEqual(
            expected(Pad(), pressed, True)[4:], [(1, JOY1 + 13, 1), (1, JOY1 + 14, 1)]
        )
        self.assertEqual(expected(pressed, pressed, True)[4:], [])
        self.assertEqual(expected(Pad(), Pad(0x1000), True)[-1], (1, 13, 1))

    def test_direction_and_trigger_edges(self):
        prior = Pad(lt=16, rt=17, lx=20000)
        pad = Pad(lt=17, rt=16, lx=20001)
        self.assertEqual(
            expected(prior, pad, True)[4:],
            [
                (1, JOY1 + 8, 1),
                (1, JOY1 + 9, 0),
                (1, 135, 1),
            ],
        )
        self.assertEqual(expected(pad, pad, True)[4:], [])
