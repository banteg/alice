"""Compare CodeView records and auxiliary executable sections in the VC9 renderer.

The original /Zi objects reference the studio PDB. /Z7 uses local type tables.
Compare names and locations without equating unrelated type or file indices.
"""

import csv
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from struct import unpack_from

from link_audit import object_parts
from probe_pmove import DIR32, REL32, u32


def subsections(block):
    if block[:4] != b"\x04\0\0\0":
        raise ValueError("expected CodeView C13")
    p = 4
    while p < len(block):
        if p + 8 > len(block):
            raise ValueError("truncated CodeView header")
        kind, length = unpack_from("<II", block, p)
        p += 8
        if p + length > len(block):
            raise ValueError("truncated CodeView subsection")
        yield kind, p, block[p : p + length]
        p += (length + 3) & ~3


def symbol_records(block):
    p = 0
    while p < len(block):
        if p + 4 > len(block):
            raise ValueError("truncated symbol header")
        size, kind = unpack_from("<HH", block, p)
        if size < 2 or p + 2 + size > len(block):
            raise ValueError("truncated symbol")
        yield kind, p + 4, block[p + 4 : p + 2 + size]
        p += 2 + size


def address(refs, pos):
    # IMAGE_REL_I386_SECREL followed by IMAGE_REL_I386_SECTION. The pair
    # must use the same symbol index, even if multiple names coincide.
    idx, kind = refs.get(pos, (None, None))
    if kind != 11 or refs.get(pos + 4) != (idx, 10):
        raise ValueError("expected paired section relocations")
    return idx


def local(kind, raw):
    if kind == 0x110B:  # S_BPREL32
        where = f"bp{unpack_from('<i', raw)[0]:+}"
        start = 8
    elif kind == 0x1106:  # S_REGISTER
        where = f"reg{unpack_from('<H', raw, 4)[0]}"
        start = 6
    elif kind == 0x1111:  # S_REGREL32
        where = f"reg{unpack_from('<H', raw, 8)[0]}{unpack_from('<i', raw)[0]:+}"
        start = 10
    else:
        raise ValueError("unknown storage class")
    if len(raw) <= start or raw.find(b"\0", start) != len(raw) - 1:
        raise ValueError("invalid local name")
    return raw[start:-1].decode("latin1") + "@" + where


def line_offsets(raw, length):
    # Only one file block per contribution, no columns. Preserve repeated
    # addresses, including multiple source positions at the first instruction.
    if len(raw) < 24 or raw[:8] != bytes(8) or u32(raw, 8) != length:
        raise ValueError("unexpected line table range")
    count, size = unpack_from("<II", raw, 16)
    if size != 12 + 8 * count or len(raw) != size + 12:
        raise ValueError("unexpected C13 line block")
    offsets = [u32(raw, p) for p in range(24, len(raw), 8)]
    if offsets != sorted(offsets) or any(p >= length for p in offsets):
        raise ValueError("invalid line address")
    return offsets


@dataclass
class Procedure:
    scope: int
    bounds: bytes
    flags: int
    frame: bytes = b""
    handler: str = ""
    locations: list = field(default_factory=list)
    lines: list = field(default_factory=list)
    calls: list = field(default_factory=list)


def procedures(data):
    syms, chunks = object_parts(data)
    functions, by_index, lines = {}, {}, {}
    for seg, _, block, ptr, count in chunks:
        if seg != b".debug$S":
            continue
        refs = {}
        for i in range(count):
            pos, idx, kind = unpack_from("<IIH", data, ptr + 10 * i)
            if pos in refs or idx not in syms:
                raise ValueError("invalid debug reference")
            refs[pos] = idx, kind
        for kind, start, payload in subsections(block):
            if kind == 0xF2:  # DEBUG_S_LINES
                i = address(refs, start)
                if i in lines:
                    raise ValueError("duplicate line table")
                lines[i] = payload
            if kind != 0xF1:  # DEBUG_S_SYMBOLS
                continue
            current = None
            for tag, offset, raw in symbol_records(payload):
                pos = start + offset
                if tag in (0x110F, 0x1110):  # S_LPROC32 / S_GPROC32
                    key = address(refs, pos + 28)
                    sym = syms[key]
                    # Two lens-flare deleting destructors refer to their
                    # external declaration. Require a unique definition in
                    # this object, with the same linkage and function type.
                    if not sym.section and sym.storage == 2 and not sym.value:
                        (sym,) = (
                            candidate
                            for candidate in syms.values()
                            if candidate.section > 0
                            and candidate.storage == sym.storage
                            and candidate.type == sym.type
                            and candidate.name == sym.name
                        )
                    if (
                        current is not None
                        or sym.name in functions
                        or sym.type != 32
                        or sym.section <= 0
                        or sym.value
                        or len(raw) < 36
                        or raw[28:34] != bytes(6)
                    ):
                        raise ValueError(f"unexpected procedure {sym.name}")
                    name, _, body, _, _ = chunks[sym.section - 1]
                    length = len(body)
                    if not name.startswith(b".text") or length != u32(raw, 12):
                        raise ValueError(f"invalid procedure length for {sym.name}")
                    current = Procedure(tag, raw[12:24], raw[34])
                    functions[sym.name] = by_index[key] = current
                elif tag == 6:  # S_END
                    if current is None or not current.frame:
                        raise ValueError("procedure missing frame")
                    current = None
                elif current is None:
                    continue
                elif tag == 0x1012:  # S_FRAMEPROC
                    if current.frame or len(raw) != 26:
                        raise ValueError("unexpected frame record")
                    current.frame = raw
                    if pos + 16 in refs:
                        current.handler = syms[address(refs, pos + 16)].name
                elif tag in (0x110B, 0x1106, 0x1111):
                    current.locations.append(local(tag, raw))
                elif tag == 0x1139:  # S_CALLSITEINFO
                    if (
                        address(refs, pos) != key
                        or len(raw) != 12
                        or u32(raw, 0) >= length
                    ):
                        raise ValueError("invalid call site")
                    current.calls.append(u32(raw, 0))
            if current is not None:
                raise ValueError("unterminated procedure")
    if lines.keys() - by_index.keys():
        raise ValueError("line table without a procedure")
    for idx, raw in lines.items():
        proc = by_index[idx]
        proc.lines = line_offsets(raw, u32(proc.bounds, 0))
    return functions


def auxiliary(data):
    """Include constructors, destructors and unwind code outside plain .text."""
    syms, chunks = object_parts(data)
    labels = defaultdict(list)
    for sym in syms.values():
        if sym.section > 0 and not sym.name.startswith("."):
            labels[sym.section].append((sym.value, sym.name, sym.type, sym.storage))
    result = {}
    for i, (seg, _, body, ptr, count) in enumerate(chunks, 1):
        if not seg.startswith(b".text$"):
            continue
        entries = sorted(labels[i])
        if not entries or entries[0][0] != 0:
            raise ValueError("auxiliary code without an entry")
        key = seg.decode(), entries[0][1]
        if key in result:
            raise ValueError("duplicate auxiliary entry")
        refs = []
        for j in range(count):
            pos, idx, kind = unpack_from("<IIH", data, ptr + 10 * j)
            if pos + 4 > len(body) or kind not in (DIR32, REL32):
                raise ValueError("unexpected auxiliary relocation")
            refs.append((pos, syms[idx].name, kind))
        result[key] = body, sorted(refs), entries
    return result


def compare(before, after):
    """Summarize debug evidence independently of the machine-code grades."""
    if before is None or after is None:
        return ["added" if before is None else "missing"] + ["-"] * 10
    a, b = Counter(before.locations), Counter(after.locations)
    same = (before.scope, before.bounds, before.flags) == (
        after.scope,
        after.bounds,
        after.flags,
    )
    frame = (before.frame, before.handler) == (after.frame, after.handler)
    if before.calls != after.calls:
        raise ValueError("call-site offsets differ")
    return [
        "equal" if same else "different",
        "equal" if frame else "different",
        len(before.calls),
        a.total(),
        b.total(),
        (a & b).total(),
        ";".join(sorted((a - b).elements())) or "-",
        ";".join(sorted((b - a).elements())) or "-",
        len(before.lines),
        len(after.lines),
        (Counter(before.lines) & Counter(after.lines)).total(),
    ]


def report(pairs, out):
    with (
        (out / "renderer-debug.tsv").open("x") as log,
        (out / "renderer-extra.tsv").open("x") as extra,
    ):
        writer = csv.writer(log, delimiter="\t", lineterminator="\n")
        writer.writerow(
            [
                "member",
                "symbol",
                "procedure",
                "frame",
                "call_sites",
                "original_locals",
                "rebuilt_locals",
                "shared_locals",
                "original_only",
                "rebuilt_only",
                "original_lines",
                "rebuilt_lines",
                "shared_lines",
            ]
        )
        aux = csv.writer(extra, delimiter="\t", lineterminator="\n")
        aux.writerow(
            ["member", "section", "entry", "bytes", "refs", "symbols", "result"]
        )
        for member, original, rebuilt in pairs:
            a, b = procedures(original), procedures(rebuilt)
            for name in sorted(a.keys() | b.keys()):
                writer.writerow([member, name, *compare(a.get(name), b.get(name))])
            left, right = auxiliary(original), auxiliary(rebuilt)
            if left.keys() != right.keys():
                raise ValueError(f"auxiliary code inventory changed in {member}")
            for key in sorted(left):
                code, refs, symbols = left[key]
                result = "equal" if left[key] == right[key] else "different"
                aux.writerow([member, *key, len(code), len(refs), len(symbols), result])
