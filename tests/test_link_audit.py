"""Small relocation checks with synthetic PE regions and i386 contributions."""

import sys
import unittest
from pathlib import Path
from struct import pack

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from call_targets import Callee, follow_calls, registered_check
from confirmed import Metadata, summarize
from link_audit import (
    Contribution,
    Evidence,
    Reference,
    Region,
    Symbol,
    audit,
    layout_rows,
)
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


class LayoutTests(unittest.TestCase):
    def test_physical_operands_offsets_and_zero_filled_data(self):
        symbol = Symbol("table", 0, 0, 0, 2)
        refs = [Reference(i, DIR32, symbol) for i in (0, 4)]
        f = body("foo", pack("<ii", -4, 32), refs)
        parts = {
            b".text": Region(BASE, pack("<II", DATA + 12, DATA + 48), 8),
            b".data": Region(DATA, b"", 64),
        }
        rows = list(layout_rows([(f, BASE), (f, BASE)], parts, {"table"}))
        self.assertEqual(rows, [["table", "0x00430010", 1, 2, "-4:1 32:1"]])
        parts[b".text"] = Region(BASE, pack("<II", DATA + 12, DATA + 44), 8)
        with self.assertRaisesRegex(ValueError, "Split structure"):
            list(layout_rows([(f, BASE)], parts, {"table"}))


class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.metadata = Metadata()
        self.metadata.bind("object", DATA)
        self.metadata.bind("method", BASE, entry="virtual")
        # mov eax, object+4; ret
        self.code = b"\xb8" + pack("<I", DATA + 4) + b"\xc3"
        self.parts = {b".text": Region(BASE, self.code, len(self.code))}

    def method(self, name="method", *, storage=2, unit="a.cpp", tail=b"\xc3"):
        target = Symbol("object", 0, 0, 0, storage)
        return body(
            name,
            b"\xb8" + pack("<I", 4) + tail,
            [Reference(1, DIR32, target)],
            unit=unit,
        )

    def compare(self, located=(), called=(), copies=(), fixups=True):
        return list(
            self.metadata.compare(
                located, called, {"method": copies}, self.parts, lambda *_: fixups
            )
        )

    def test_address_addend_and_same_body_by_three_routes(self):
        f = self.method()
        called = [(f, Callee(BASE, 1, "unresolved"))]
        (row,) = self.compare([(f, BASE)], called, [f])
        self.assertEqual(
            row, ["0x00401000", 6, "search", "a.cpp", "method", "object=0x00430000"]
        )
        self.assertEqual(self.compare(called=called, copies=[f])[0][2], "call")
        self.assertEqual(self.compare(copies=[f])[0][2], "virtual")

    def test_external_only_all_copies_and_body_bytes(self):
        f = self.method()
        other = self.method(unit="b.cpp", tail=b"\xcc")
        for copies in ([other], [f, other], [self.method(storage=3)]):
            self.assertEqual(self.compare(copies=copies), [])
        self.assertEqual(self.compare(copies=[f], fixups=False), [])
        self.assertEqual(self.compare(copies=[self.method(tail=b"\xc3\x90")]), [])

    def test_disagreements_cannot_be_used_as_anchors(self):
        self.metadata.bind("object", DATA)
        with self.assertRaisesRegex(ValueError, "Conflicting metadata"):
            self.metadata.bind("object", DATA + 4)
        self.parts[b".text"] = Region(BASE, b"\xb8" + pack("<I", DATA) + b"\xc3", 6)
        self.assertEqual(self.compare(copies=[self.method()]), [])
        with self.assertRaisesRegex(ValueError, "contradicts"):
            self.compare([(self.method(), BASE)])

    def test_overlap_and_shared_addresses(self):
        stages = {
            "search": {(0, 10), (20, 10)},
            "call": {(2, 3), (20, 10)},
            "virtual": {(0, 20)},
            "api": {(20, 10), (22, 10)},
            "metadata": {(0, 20), (22, 10)},
        }
        rows = list(summarize(stages))
        self.assertEqual(rows[1], ["call", 2, 1, 0, 3, 20])
        self.assertEqual(rows[3], ["virtual", 1, 0, 10, 3, 30])
        self.assertEqual(rows[4], ["api", 2, 1, 2, 4, 32])
        self.assertEqual(rows[5], ["metadata", 2, 0, 0, 4, 32])

    def test_initializer_cannot_supply_its_own_operands(self):
        f = self.method()
        for start in (BASE - 1, BASE, BASE + 1, BASE + 5):
            self.metadata.initializers = {(start, start + 2)}
            self.assertEqual(self.compare([(f, BASE)]), [])
        self.metadata.initializers = {(BASE - 4, BASE), (BASE + 6, BASE + 7)}
        self.assertEqual(len(self.compare([(f, BASE)])), 1)


class RegistrationTests(unittest.TestCase):
    def test_repeated_slots_do_not_count_as_code_search_or_call_evidence(self):
        known = body("known", b"\xc3")
        code = b"\xc3" * 3
        check = registered_check(
            [(known, BASE)],
            {k: [body(k, b"\xc3")] for k in ("known", "called", "short")},
            {(BASE + 1, 1)},
            {b".text": Region(BASE, code, len(code))},
            lambda *_: True,
        )
        self.assertEqual(check(None, 0), ("-", "-", "-"))
        self.assertEqual(check("known", BASE), (1, "equal", "search"))
        self.assertEqual(check("called", BASE + 1), (1, "equal", "call"))
        for _ in range(2):
            self.assertEqual(check("short", BASE + 2), (1, "equal", "-"))
        with self.assertRaisesRegex(ValueError, "Competing registration"):
            check("short", BASE)

    def test_every_compiler_copy_must_agree(self):
        copies = [body("f", b"\xc3"), body("f", b"\xcc", unit="other.c")]
        check = registered_check(
            [],
            {"f": copies},
            set(),
            {b".text": Region(BASE, b"\xc3", 1)},
            lambda *_: True,
        )
        for name in ("f", "absent"):
            with self.assertRaisesRegex(ValueError, "inconsistent"):
                check(name, BASE)


class CallTargetTests(unittest.TestCase):
    def setUp(self):
        self.text = bytearray(128)
        self.located = []
        self.pending = []

    def put(self, start, name, target=None, *, pending=False, opcode=0xE8):
        if target is None:
            fn = body(name, b"\xc3")
        else:
            symbol, dest = target
            ref = Reference(1, REL32, Symbol(symbol, 0, 0, 32, 2))
            fn = body(name, bytes([opcode]) + bytes(4) + b"\xc3", [ref])
            self.text[start + 1 : start + 5] = pack("<i", dest - start - 5)
        self.text[start] = fn.code[0]
        self.text[start + len(fn.code) - 1] = 0xC3
        if pending:
            self.pending.append((name, fn))
        else:
            self.located.append((fn, BASE + start))

    def check(self, fixups=lambda *_: True):
        parts = {b".text": Region(BASE, bytes(self.text), len(self.text))}
        return dict(follow_calls(self.located, self.pending, parts, fixups))

    def test_relink_only_from_original_search(self):
        self.put(0, "caller", ("wrapper", 20))
        self.put(10, "other", ("wrapper", 20), opcode=0xE9)
        self.put(20, "wrapper", ("worker", 40), pending=True)
        self.put(40, "worker")
        self.assertEqual(self.check(), {"wrapper": Callee(BASE + 20, 2, "equal")})
        self.assertEqual(self.check(lambda *_: False)["wrapper"].evidence, "fixups")
        for byte in (20, 21, 25):
            self.text[byte] ^= 1
            self.assertEqual(self.check()["wrapper"].evidence, "different")
            self.text[byte] ^= 1
        # The worker also matches as a called body. It cannot supply the
        # wrapper's operand once it leaves the set of primary candidates.
        self.located.pop()
        self.put(40, "worker", pending=True)
        self.put(60, "third", ("worker", 40))
        found = self.check()
        self.assertEqual(found["wrapper"].evidence, "unresolved")
        self.assertEqual(found["worker"].evidence, "equal")

    def test_ignore_conflicting_or_reused_evidence(self):
        self.put(0, "first", ("test", 40))
        self.put(0, "folded", ("test", 40))
        self.put(40, "test", pending=True)
        self.assertEqual(self.check()["test"].callers, 1)
        # One instruction, two different symbols. Neither gets a vote.
        self.put(0, "diff", ("alternative", 40))
        self.assertFalse(self.check())
        self.put(10, "second", ("test", 40))
        self.put(20, "third", ("test", 50))
        self.assertFalse(self.check())

    def test_reject_addends_non_calls_and_out_of_range_targets(self):
        self.put(0, "jump_if", ("test", 40), opcode=0x85)
        self.put(10, "address_inside", ("test", 40))
        self.located[-1][0].code = b"\xe8\x01\x00\x00\x00\xc3"
        self.put(40, "test", pending=True)
        self.assertFalse(self.check())
        self.put(20, "call", ("test", 130))
        self.assertEqual(self.check()["test"].evidence, "outside")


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
