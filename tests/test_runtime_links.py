"""Synthetic library code with repeated functions and independent call sites."""

import sys
import unittest
from pathlib import Path
from struct import pack

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from link_audit import Contribution, Reference, Region, Symbol
from probe_pmove import DIR32, REL32
from runtime_links import Location, Runtime, agrees, linked_start, reached

START = 0x401000


def code(name, raw, refs=()):
    return Contribution("example.obj", 1, Symbol(name, 0, 1, 32, 2), raw, refs)


def function(offset, name):
    return Reference(offset, REL32, Symbol(name, 0, 0, 32, 2))


def no_fixups(start, size, offsets):
    return not offsets


def text(raw):
    return Region(START, raw, len(raw))


class LibraryTests(unittest.TestCase):
    def test_only_one_wrapper_calls_the_expected_address(self):
        wrapper = code("_atoi", b"\x8b\xff\x5d\xe9" + bytes(4), [function(4, "_atol")])

        def linked(start, target):
            blob = bytearray(wrapper.code)
            wrapper.refs[0].apply(blob, start, target)
            return bytes(blob)

        a, b = START + 200, START + 250
        image = text(linked(START, b) + linked(START + 8, a))
        known = {"_atol": Location(a, "unique")}
        self.assertIsNone(linked_start(wrapper, image, no_fixups, {}))
        self.assertEqual(
            linked_start(wrapper, image, no_fixups, known),
            Location(START + 8, "linked", ("_atol",)),
        )
        same = text(linked(START, a) + linked(START + 8, a))
        self.assertIsNone(linked_start(wrapper, same, no_fixups, known))

    def test_multi_entry_dispatch_requires_both_targets_and_shared_table(self):
        table = Symbol("table", 0, 0, 0, 2)
        pair = code(
            "atan",
            (b"\xba" + bytes(4) + b"\xe9" + bytes(4)) * 2,
            [
                Reference(1, DIR32, table),
                function(6, "ordinary"),
                Reference(11, DIR32, table),
                function(16, "intrinsic"),
            ],
        )

        def fix(start, size, offsets):
            return offsets == [1, 11]

        block = bytearray(pair.code)
        for ref, address in zip(
            pair.refs, [0x500000, START + 128, 0x500000, START + 256]
        ):
            ref.apply(block, START, address)
        known = {
            "ordinary": Location(START + 128, "unique"),
            "intrinsic": Location(START + 256, "unique"),
        }
        image = text(bytes(block))
        self.assertIsNone(linked_start(pair, image, no_fixups, known))
        self.assertIsNone(
            linked_start(pair, image, fix, {"ordinary": known["ordinary"]})
        )
        self.assertEqual(linked_start(pair, image, fix, known).address, START)
        block[11:15] = pack("<I", 0x500004)
        self.assertIsNone(linked_start(pair, text(bytes(block)), fix, known))

    def test_repeated_code_needs_distinct_consistent_callers(self):
        stub = code("stub", b"\x90\xc3")
        image = text(stub.code * 2)
        target = START + 3
        self.assertEqual(
            reached(stub, 1, {target: {100, 200}}, image, no_fixups, {}),
            Location(START + 2, "callers", ("0x00000064", "0x000000c8")),
        )
        for votes in (
            {target: {100}},
            {target: {100, 200}, START + 1: {300}},
            {target: {START + 2, 200}},
            {target + 1: {100, 200}},
            {START + 2: {100, 200}},
        ):
            with self.subTest(votes=votes):
                self.assertIsNone(reached(stub, 1, votes, image, no_fixups, {}))

    def test_check_local_jump_table_offset(self):
        ref = Reference(1, DIR32, Symbol("switch", 5, 1, 0, 3))
        stub = code("stub", b"\xb8" + bytes(4) + b"\xc3", [ref])

        def valid(dest):
            return agrees(
                stub,
                START,
                text(b"\xb8" + pack("<I", dest) + b"\xc3"),
                lambda a, n, v: v == [1],
                {},
            )

        self.assertTrue(valid(START + 5))
        self.assertFalse(valid(START + 4))

    def test_game_operands_never_vote(self):
        runtime = Runtime([])
        stub = code("stub", b"\xc3")
        runtime.sections = [(stub, [stub.entry])]
        runtime.definitions["stub"] = (stub, 0)
        self.assertEqual(
            runtime.locate({"stub"}, text(b"\xc3\xc3"), lambda *_: "short", no_fixups),
            {},
        )
