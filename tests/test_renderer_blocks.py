import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from probe_pmove import DIR32, REL32
from renderer_blocks import (
    LIGHTS,
    Span,
    audit,
    boundaries,
    evaluate,
    expression,
    operands,
)


def pointers(store="897c244c", symbol="_tess", addend=4, branch=False):
    start = 0x53
    prefix = bytearray(b"\x90" * start)
    if branch:
        prefix[:2] = bytes((0xEB, start + 4 - 2))
    move = b"\xbe" + addend.to_bytes(4, "little")
    save = bytes.fromhex(store)
    a = bytes(prefix) + save + move + b"\xc3"
    b = bytes(prefix) + move + save + b"\xc3"
    return (a, [(start + 5, symbol, DIR32)]), (b, [(start + 1, symbol, DIR32)])


class RendererBlocks(unittest.TestCase):
    def test_swapped_store_depends_on_source_register(self):
        a, b = pointers()
        self.assertEqual(len(list(audit(LIGHTS, a, b))), 1)
        # Change EDI to ESI on both sides. The store now observes the
        # newly assigned pointer only in the reordered program.
        with self.assertRaisesRegex(ValueError, "different result"):
            list(audit(LIGHTS, *pointers("8974244c")))

    def test_keep_symbol_addend_and_unmodified_tail(self):
        a, b = pointers()
        for changed in (
            pointers(symbol="_other")[1],
            pointers(addend=8)[1],
            (b[0][:-1] + b"\x90", b[1]),
        ):
            with self.assertRaises(ValueError):
                list(audit(LIGHTS, a, changed))

    def test_control_flow(self):
        with self.assertRaisesRegex(ValueError, "branch inside"):
            list(audit(LIGHTS, *pointers(branch=True)))
        for code in (b"\xff\xe0", b"\x0f\x05", b"\xeb\x01\xc3", b"\xe8\0\0\0\0"):
            with self.assertRaises(ValueError):
                boundaries(code, {})
        self.assertEqual(
            boundaries(b"\xe8\0\0\0\0\xc3", {1: ("_f", REL32)})[0], {0, 5, 6}
        )
        for refs in (
            [(1, "a", DIR32), (4, "b", DIR32)],
            [(6, "a", DIR32)],
            [(1, (3, 2), DIR32)],
        ):
            with self.assertRaises(ValueError):
                operands(refs, 8)

    def test_commute_finite_addition_only(self):
        # Load from an absolute symbol or EBP+72 first. Each value is an
        # independent input. Changing FADD to FSUBR distinguishes the orders.
        def order(reverse, subtract):
            lhs, rhs = b"\x05\0\0\0\0", b"\x45\x48"
            if reverse:
                lhs, rhs = rhs, lhs
            op = (rhs[0] | (0x28 if subtract else 0)).to_bytes(1)
            code = b"\xd9" + lhs + b"\xd8" + op + rhs[1:]
            return evaluate(
                code,
                {5 if reverse else 2: ("_origin", DIR32)},
                Span(0, len(code), "sum"),
            )

        self.assertEqual(order(False, False), order(True, False))
        self.assertNotEqual(order(False, True), order(True, True))
        self.assertNotEqual(
            expression("+", expression("+", "a", "b"), "c"),
            expression("+", "a", expression("+", "b", "c")),
        )

    def test_unconsumed_reference_or_unmodeled_opcode(self):
        span = Span(0, 2, "test")
        for code, refs in ((b"\xd9\xc0", {1: ("_a", DIR32)}), (b"\xd9\xe0", {})):
            with self.assertRaises(ValueError):
                evaluate(code, refs, span)
