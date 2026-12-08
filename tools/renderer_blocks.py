"""Audit the remaining VC9 renderer differences under a restricted x86 model.

Compare instruction schedules, COFF operands and expression trees. Only
finite, nontrapping arithmetic on ordinary disjoint objects is in scope.
This is separate from the exact byte and relocation comparison.
"""

from collections import Counter
from dataclasses import dataclass
from itertools import pairwise
from struct import unpack_from

from probe_pmove import DIR32, REL32


@dataclass(frozen=True)
class Span:
    start: int
    stop: int
    operation: str


PROJECTION = "_RB_ProjectionShadowDeform"
SKELETON = "_R_AddSkelSurfaces_V2"
LIGHTS = "?RB_Light_Sphere_ExactDLights@@YAXPAE@Z"
SPANS = {
    LIGHTS: [Span(0x53, 0x5C, "pointer setup")],
    SKELETON: [
        Span(0x24B, 0x254, "origin x"),
        Span(0x259, 0x262, "origin y"),
        Span(0x11F3, 0x11FE, "surface loads"),
    ],
    PROJECTION: [
        Span(0x2D1, 0x338, "projection loop"),
        Span(0x6D3, 0x6FB, "whole face x+y"),
        Span(0x929, 0x94E, "whole face products"),
        Span(0xA58, 0xA79, "partial face x+y"),
        Span(0xB85, 0xB9F, "partial face products"),
        Span(0xBDB, 0xBE3, "projection scale"),
    ],
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def modrm_end(code, p):
    mode, rm = code[p] >> 6, code[p] & 7
    p += 1
    if rm == 4 and mode != 3:  # SIB
        rm = code[p] & 7
        p += 1
    if mode == 0 and rm == 5:
        return p + 4
    return p + (0, 1, 4, 0)[mode]


def boundaries(code, refs):
    """Linear decode of the i386 forms used by the three pinned procedures.

    Reject indirect jumps, embedded tables and unrecognized instruction
    formats. Calls to outside procedures are assumed to return normally.
    """
    starts, edges = set(), []
    p = 0
    while p < len(code):
        start = p
        starts.add(p)
        op = code[p]
        p += 1
        if op == 0x0F:
            op = 0xF00 + code[p]
            p += 1
        if 0x70 <= op <= 0x7F or 0xF80 <= op <= 0xF8F or op in (0xE9, 0xEB):
            n = 1 if op <= 0x7F or op == 0xEB else 4
            require(p not in refs, "unexpected relocated branch")
            delta = int.from_bytes(code[p : p + n], "little", signed=True)
            p += n
            edges.append((start, p + delta))
        elif op == 0xE8:
            require(p in refs and refs[p][1] == REL32, "unresolved local call")
            p += 4
        elif op == 0xF3:
            require(code[p] in (0xA5, 0xAB), "unexpected repeat prefix")
            p += 1
        elif op in (0x6A, 0xA8):
            p += 1
        elif 0xB8 <= op <= 0xBF or op in (5, 0x3D, 0x68, 0xA1, 0xA3, 0xA9):
            p += 4
        elif 0x40 <= op <= 0x5F or op in (0x90, 0x99, 0xC3):
            continue
        elif 0xD8 <= op <= 0xDF or op in (
            1,
            3,
            0xB,
            0x21,
            0x23,
            0x2B,
            0x33,
            0x39,
            0x3B,
            0x69,
            0x6B,
            0x81,
            0x83,
            0x85,
            0x88,
            0x89,
            0x8A,
            0x8B,
            0x8D,
            0xC1,
            0xC6,
            0xC7,
            0xD3,
            0xF6,
            0xF7,
            0xFF,
            0xFB6,
        ):
            sub = (code[p] >> 3) & 7
            if op == 0xFF:
                require(sub in (0, 1, 2), "unexpected indirect transfer")
            p = modrm_end(code, p)
            if op in (0x6B, 0x83, 0xC1, 0xC6) or (op == 0xF6 and sub == 0):
                p += 1
            if op in (0x69, 0x81, 0xC7) or (op == 0xF7 and sub == 0):
                p += 4
        else:
            raise ValueError(f"unknown instruction format at {start:#x}: {op:#x}")
    require(
        p == len(code) and all(q in starts for _, q in edges),
        "invalid instruction boundary",
    )
    return starts | {p}, edges


def expression(op, a, b):
    # Addition and multiplication commute for finite operands. Preserve
    # subtraction order, precision boundaries and all parenthesization.
    if op in ("+", "*") and repr(a) > repr(b):
        a, b = b, a
    return op, a, b


def evaluate(code, refs, span):
    """Execute one straight-line fragment or one arbitrary loop iteration."""
    start, stop = span.start, span.stop
    pending = dict(refs)
    # Unknown incoming x87 values, with enough stack space for the fragment.
    fp = [("input", j) for j in range(4)]
    memory = {}
    stores = []
    regs = [("reg", i, 0) for i in range(8)]
    writes = {}
    flags = None
    loop = span.operation == "projection loop"

    def word(at):
        symbol, kind = pending.pop(at, ("", DIR32))
        require(kind == DIR32, "non-absolute operand")
        return symbol, unpack_from("<i", code, at)[0]

    if loop:
        # EAX is the byte offset of an arbitrary vertex at the loop head.
        # ECX points into that vertex. The two programs choose different
        # reference coordinates. Both advance by 16 bytes per iteration.
        require(
            code[start] == 0xB9 and code[start + 5 : start + 7] == b"\x33\xc0",
            "loop setup",
        )
        symbol, bias = word(start + 1)
        require(symbol == "_tess", "unexpected vertex base")
        regs[0] = ("vertex", "", 0)
        regs[1] = ("vertex", symbol, bias)
        start += 7
        stop -= 2
        require(
            code[stop : stop + 2] == b"\x75\xa0" and stop + 2 - 96 == start, "loop edge"
        )

    def operand(p):
        mode, rm = code[p] >> 6, code[p] & 7
        p += 1
        base = regs[rm]
        if rm == 4:
            sib = code[p]
            p += 1
            if sib == 0x85 and mode == 0:
                base = ("scaled", regs[0], 0)
                rm = 5
            else:
                require(sib == 0x24, "unexpected address scale")
        elif rm == 5 and mode == 0:
            base = ("absolute", "", 0)
        if mode == 2 or (mode == 0 and rm == 5):
            name, disp = word(p)
            p += 4
        elif mode == 1:
            name, disp = "", unpack_from("<b", code, p)[0]
            p += 1
        else:
            require(mode == 0, "not a memory operand")
            name, disp = "", 0
        tag, reg, offset = base
        if tag == "vertex":
            require(not (reg and name), "double vertex relocation")
            return (tag, reg or name, offset + disp), p
        return (tag, reg, name, offset + disp), p

    def read(key):
        return memory.get(key, ("load", key))

    def write(key, value):
        memory[key] = value
        stores.append((key, value))

    p = start
    while p < stop:
        op, mod = code[p : p + 2]
        field = (mod >> 3) & 7
        if op == 0xBE:  # mov esi, imm32
            regs[6] = writes[6] = ("address", *word(p + 1))
            p += 5
        elif op == 0x83 and mod in (0xC0, 0xC1, 0xC4, 0xEA):
            # add eax/ecx/esp, imm8 or sub edx, imm8
            i = mod & 7
            tag, reg, delta = regs[i]
            imm = unpack_from("<b", code, p + 2)[0]
            flags = (mod, regs[i], imm)
            regs[i] = writes[i] = (tag, reg, delta + (-imm if mod == 0xEA else imm))
            p += 3
        elif op in (0x89, 0x8B):
            key, p = operand(p + 1)
            if op == 0x89:
                write(key, regs[field])
            else:
                regs[field] = writes[field] = ("indirect", read(key), 0)
        elif op in (0xD8, 0xD9) and mod < 0xC0:
            key, p = operand(p + 1)
            if op == 0xD9 and field == 0:
                fp.insert(0, read(key))
            elif op == 0xD9 and field == 3:
                write(key, ("float32", fp.pop(0)))
            elif op == 0xD8 and field in (0, 1):
                fp[0] = expression("+" if field == 0 else "*", fp[0], read(key))
            elif op == 0xD8 and field == 5:
                fp[0] = expression("-", read(key), fp[0])
            else:
                raise ValueError(f"unmodeled memory operation {op:02x} {mod:02x}")
        else:
            i = mod & 7
            if op == 0xD9 and 0xC0 <= mod <= 0xC7:
                fp.insert(0, fp[i])
            elif op == 0xD9 and 0xC8 <= mod <= 0xCF:
                fp[0], fp[i] = fp[i], fp[0]
            elif op == 0xD8 and 0xC0 <= mod <= 0xCF:
                fp[0] = expression("+" if field == 0 else "*", fp[0], fp[i])
            elif op == 0xDE and field in (0, 1, 5) and mod >= 0xC0 and i:
                fp[i] = expression({0: "+", 1: "*", 5: "-"}[field], fp[i], fp[0])
                fp.pop(0)
            else:
                raise ValueError(f"unmodeled operation at {p:#x}")
            p += 2
        require(len(fp) <= 8, "x87 stack overflow")
    require(p == stop and not pending, "unconsumed operand or partial instruction")
    if loop:
        require(writes.pop(1) == ("vertex", "_tess", bias + 16), "wrong vertex stride")
        require(
            writes[0] == ("vertex", "", 16) and writes[2] == ("reg", 2, -1),
            "loop induction",
        )
        require(flags == (0xEA, ("reg", 2, 0), 1), "loop count")
        require(fp == [("input", j) for j in range(4)], "loop changed x87 stack")
    return fp, writes, flags, stores


def operands(refs, length):
    result = {}
    for p, name, kind in refs:
        require(
            isinstance(name, str) and kind in (DIR32, REL32), "unexpected reference"
        )
        require(0 <= p <= length - 4 and p not in result, "invalid relocation offset")
        result[p] = (name, kind)
    keys = sorted(result)
    require(all(b - a >= 4 for a, b in pairwise(keys)), "overlapping relocations")
    return result


def projection_exit(code, refs, starts, edges):
    """Check the lifetime of the biased vertex pointer across both successors.

    For a positive vertex count, ECX is dead at the end of the loop. With
    indices, the next loop initializes ECX from ESI. Without indices, the
    vertex clear reloads the count. Neither path observes the old pointer.
    """

    def count(pos):
        require(refs[pos] == ("_tess", DIR32), "unexpected vertex count reference")
        return unpack_from("<I", code, pos)[0]

    require(
        count(0x2CD) == count(0x3D8) == count(0x3F1) == 0x317054,
        "different vertex counts",
    )
    require(code[0x2CB:0x2CD] == b"\x8b\x15", "missing count load into EDX")

    # Match the instruction forms up to both definitions. The only stores
    # modify the shadow count and index count, never the vertex count.
    def path(start, end, forms):
        points = sorted(p for p in starts if start <= p < end)
        for p, form in zip(points, forms.split(), strict=True):
            require(
                code.startswith(bytes.fromhex(form), p),
                f"unexpected loop successor at {p:#x}",
            )

    path(
        0x338,
        0x373,
        "8b2d ddd9 a1 8b1d 33f6 a3 85ed 0f8e dd05 8d14dd 2bd3 8d1495 8d4e03",
    )
    path(0x3D6, 0x3F5, "833d ddda ddd9 c705 ddd8 7e 8b0d")
    require(
        (0x354, 0x3D6) in edges and code[0x3DC] == 0,
        "unexpected index branch or count test",
    )
    require(
        refs[0x34E] == ("_shadowVertNum", DIR32) and count(0x3E3) == 0x317050,
        "unexpected count store",
    )


def audit(name, original, rebuilt):
    """Require exact equality outside the reviewed fragments, including operands."""
    spans = SPANS[name]
    left, right = original[0], rebuilt[0]
    require(len(left) == len(right), "changed function length")
    sides = []
    for code, targets in (original, rebuilt):
        refs = operands(targets, len(code))
        starts, edges = boundaries(code, refs)
        if name == PROJECTION:
            projection_exit(code, refs, starts, edges)
        regions = []
        for span in spans:
            x, y = span.start, span.stop
            require(x in starts and y in starts, "not instruction boundaries")
            for src, dst in edges:
                if x < dst < y or x <= src < y:
                    require(
                        name == PROJECTION and (src, dst) == (0x336, 0x2D8),
                        "branch inside fragment",
                    )
            inner = {}
            for p in list(refs):
                if p < y and p + 4 > x:
                    require(x <= p <= y - 4, "split relocation")
                    inner[p] = refs.pop(p)
            regions.append((inner, evaluate(code, inner, span)))
        sides.append((refs, edges, regions))
    a, b = sides
    require(a[:2] == b[:2], "different external reference or branch")
    last = 0
    for span, (r, x), (s, y) in zip(spans, a[2], b[2], strict=True):
        require(
            left[last : span.start] == right[last : span.start],
            "unexplained changed bytes",
        )
        require(x == y, f"different result in {span.operation}")
        lo, hi = span.start, span.stop
        changed = sum(i != j for i, j in zip(left[lo:hi], right[lo:hi], strict=True))
        require(Counter(r.values()) == Counter(s.values()), "changed target inventory")
        yield (name, hex(lo), hex(hi), span.operation, changed, len(r))
        last = hi
    require(left[last:] == right[last:], "unexplained changed tail")
