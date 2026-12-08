"""Small relocation checks with synthetic PE regions and i386 contributions."""

import sys
import unittest
from pathlib import Path
from struct import pack

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from link_audit import Contribution, Evidence, Reference, Region, Symbol, audit
from probe_pmove import DIR32, REL32

BASE = 0x401000
DATA = 0x430000


def body(name, code, refs=(), *, unit="test.c", section=1, storage=2):
    return Contribution(
        unit, section, Symbol(name, 0, section, 32, storage), code, refs
    )


def compare(text, located, ro=b"", rw=b"", zero=0):
    return audit(
        [(f, BASE + pos) for f, pos in located],
        {
            b".text": Region(BASE, text, len(text)),
            b".rdata": Region(DATA, ro, len(ro)),
            b".data": Region(DATA + 4096, rw, len(rw) + zero),
        },
    )


class LinkAuditTests(unittest.TestCase):
    def test_relative_call_with_addend_and_local_label(self):
        target = body("callee", b"\x90\xc3", unit="callee.c")
        label = Symbol("$LN8", 9, 1, 0, 6)
        external = Symbol("callee", 0, 0, 32, 2)
        source = body(
            "caller",
            b"\xe8" + pack("<II", 1, 0) + b"\xc3",
            [Reference(1, REL32, external), Reference(5, DIR32, label)],
        )
        # The call addresses the second byte of the target, behind the caller.
        text = target.code + b"\xe8" + pack("<iI", 1 - 7, BASE + 11) + b"\xc3"
        located = [(source, 2), (target, 0)]
        result, counts, issues = compare(text, located)
        self.assertEqual(
            result,
            {
                ("test.c", "caller"): Evidence.ANCHORED,
                ("callee.c", "callee"): Evidence.FIXED,
            },
        )
        self.assertEqual(counts, {Evidence.ANCHORED: 2})
        self.assertFalse(issues)
        for pos in (3, 7):
            bad = bytearray(text)
            bad[pos] += 1
            verdicts, _, issues = compare(bad, located)
            self.assertEqual(verdicts["test.c", "caller"], Evidence.CONTRADICTION)
            self.assertEqual(len(issues), 1)
        with self.assertRaisesRegex(ValueError, "relinked bytes"):
            compare(text[:-1] + b"\x90", located)

    def test_repeated_references_and_folded_code_are_one_witness(self):
        name = Symbol("global", 0, 0, 0, 2)
        refs = [Reference(pos, DIR32, name) for pos in (0, 4)]
        one = body("a", pack("<II", 0x50, 0x100), refs)
        two = body("b", one.code, refs, unit="b.c")
        text = pack("<II", DATA + 0x50, DATA + 0x100)
        result, _, _ = compare(text, [(one, 0), (two, 0)])
        self.assertEqual(set(result.values()), {Evidence.SINGLE})
        result, _, _ = compare(text * 2, [(one, 0), (two, 8)])
        self.assertEqual(set(result.values()), {Evidence.CORROBORATED})
        result, _, issues = compare(
            text + pack("<II", DATA + 0x54, DATA + 0x104), [(one, 0), (two, 8)]
        )
        self.assertEqual(set(result.values()), {Evidence.SPLIT})
        self.assertEqual(len(issues), 2)

    def test_static_names_do_not_cross_files_or_sections(self):
        left = body("local", b"\xc3", unit="a.c", storage=3)
        right = body("local", b"\xc3", unit="b.c", storage=3)
        other = Symbol("local", 0, 3, 32, 3)
        src = body(
            "call",
            bytes(8),
            [Reference(0, DIR32, left.entry), Reference(4, DIR32, other)],
            unit="a.c",
            section=2,
        )
        text = b"\xc3\xc3" + pack("<II", BASE, BASE + 1)
        _, counts, issues = compare(text, [(left, 0), (right, 1), (src, 2)])
        self.assertEqual(counts, {Evidence.ANCHORED: 1, Evidence.SINGLE: 1})
        self.assertFalse(issues)

    def test_literals_include_offset_duplicates_and_zero_initialized_tails(self):
        def verdict(blob, value, address, **areas):
            ref = Reference(0, DIR32, Symbol("lit", value, 2, 0, 2), blob)
            results, _, _ = compare(
                pack("<I", address), [(body("a", bytes(4), [ref]), 0)], **areas
            )
            return results["test.c", "a"]

        self.assertEqual(verdict(b"ab", 1, DATA + 1, ro=b"ab"), Evidence.ANCHORED)
        self.assertEqual(
            verdict(b"ab", 0, DATA, ro=b"ab", rw=b"ab"), Evidence.REPEATED_DATA
        )
        self.assertEqual(verdict(b"aa", 0, DATA, ro=b"aaa"), Evidence.REPEATED_DATA)
        self.assertEqual(
            verdict(b"x\0", 0, DATA + 4096, rw=b"x", zero=1), Evidence.ANCHORED
        )
        self.assertEqual(
            verdict(b"\0", 0, DATA + 4100, zero=10), Evidence.REPEATED_DATA
        )
        for address in (DATA, DATA + 4095, DATA + 4097):
            self.assertEqual(
                verdict(b"ab", 0, address, ro=b"cd", rw=b"ab"), Evidence.CHANGED_DATA
            )
