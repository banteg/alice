"""Check i386 link operands after the survey has located the code independently."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from enum import IntEnum
from functools import lru_cache
from struct import pack_into, unpack_from
from typing import NamedTuple

from probe_pmove import DIR32, REL32, sections, u32


class Evidence(IntEnum):
    """Ordered by the weakest evidence needed for a whole contribution."""

    FIXED = 0  # no masked bytes
    ANCHORED = 1  # independent code or unique literal location
    REPEATED_DATA = 2  # complete literal bytes at more than one location
    CORROBORATED = 3  # two or more distinct source addresses agree
    SINGLE = 4  # no second source
    SPLIT = 5  # no anchor and competing addresses
    CHANGED_DATA = 6  # original destination lacks the complete literal
    CONTRADICTION = 7  # disagrees with an independently located target


class Symbol(NamedTuple):
    name: str
    value: int
    section: int
    type: int
    storage: int

    def key(self, unit):
        # IMAGE_SYM_CLASS_EXTERNAL symbols connect translation units. File-local
        # names can be reused by different sections even within one object.
        return (
            ("", 0, self.name) if self.storage == 2 else (unit, self.section, self.name)
        )


class Reference(NamedTuple):
    offset: int
    kind: int
    symbol: Symbol
    literal: bytes | None = None

    def target(self, code, address, text, base):
        # COFF stores the addend in the unlinked instruction. Subtract it to
        # compare the symbol itself across fields of an array or structure.
        word = u32(text, address - base + self.offset) - u32(code, self.offset)
        if self.kind == REL32:
            word += address + self.offset + 4
        return word & 0xFFFFFFFF

    def apply(self, code, address, target):
        word = target + u32(code, self.offset)
        if self.kind == REL32:
            word -= address + self.offset + 4
        pack_into("<I", code, self.offset, word & 0xFFFFFFFF)


@dataclass
class Contribution:
    unit: str
    section: int
    entry: Symbol
    code: bytes
    refs: list[Reference]

    def signature(self):
        pos = 0
        fixed = []
        absolute = []
        for ref in self.refs:
            if ref.kind == DIR32:
                absolute.append(ref.offset)
            if ref.offset > pos:
                fixed.append((pos, self.code[pos : ref.offset]))
            pos = ref.offset + 4
        if pos < len(self.code):
            fixed.append((pos, self.code[pos:]))
        return (
            len(self.code),
            tuple(sorted(fixed, key=lambda p: -len(p[1]))),
            tuple(absolute),
        )


def object_parts(data):
    """Read i386 symbols by original index, skipping auxiliary records."""
    machine, count, _, table, ns, opt, _ = unpack_from("<HHIIIHH", data)
    if machine != 0x14C or opt:
        raise ValueError("expected i386 COFF")
    symbols = {}
    i = 0
    while i < ns:
        raw, value, section, ty, storage, aux = unpack_from(
            "<8sIhHBB", data, table + 18 * i
        )
        if raw[:4] == bytes(4):
            start = table + ns * 18 + u32(raw, 4)
            raw = data[start : data.index(b"\0", start)]
        sym = Symbol(raw.rstrip(b"\0").decode("latin1"), value, section, ty, storage)
        symbols[i] = sym
        i += 1 + aux
    return symbols, list(sections(data, 20, count))


def code_references(data, symbols, parts, idx):
    """Read the operands of one code section, including multi-entry assembly."""
    _, _, code, reloc, nr = parts[idx - 1]
    refs = []
    pos = 0
    for off, target, kind in sorted(
        unpack_from("<IIH", data, reloc + 10 * j) for j in range(nr)
    ):
        if kind not in (DIR32, REL32) or off < pos or off + 4 > len(code):
            raise ValueError("unsupported relocation")
        pos = off + 4
        sym = symbols[target]
        # The x86 SEH chain head at FS:[0] has no PE base fixup. Require
        # the actual zero operand in the image instead of masking it.
        if (
            kind == DIR32
            and sym.name == "__except_list"
            and sym.section == sym.value == u32(code, off) == 0
        ):
            continue
        literal = None
        if sym.section > 0:
            name, _, blob, _, n = parts[sym.section - 1]
            if name == b".rdata" and not n and sym.value < len(blob):
                literal = blob
        refs.append(Reference(off, kind, sym, literal))
    return refs


def contributions(unit, data):
    """Yield the same single-entry .text sections used by the candidate survey."""
    symbols, parts = object_parts(data)
    entries = defaultdict(list)
    for sym in symbols.values():
        if sym.section > 0 and sym.value == 0 and sym.type == 32:
            entries[sym.section].append(sym)
    for idx, (seg, _, code, _, _) in enumerate(parts, 1):
        if seg != b".text" or len(entries[idx]) != 1:
            continue
        refs = code_references(data, symbols, parts, idx)
        yield Contribution(unit, idx, entries[idx][0], code, refs)


class Region(NamedTuple):
    start: int
    raw: bytes
    size: int

    def contains(self, address, blob):
        pos = address - self.start
        if not 0 <= pos <= self.size - len(blob):
            return False
        return self.raw[pos : pos + len(blob)].ljust(len(blob), b"\0") == blob

    def positions(self, blob):
        # A PE section may end with an implicit zero-initialized tail. Two
        # occurrences per section suffice to rule out a unique location.
        extra = min(self.size - len(self.raw), len(blob) + 1)
        haystack = self.raw + bytes(extra)
        first = haystack.find(blob)
        if first >= 0:
            yield self.start + first
            second = haystack.find(blob, first + 1)
            if second >= 0:
                yield self.start + second


def image_parts(data):
    pe = u32(data, 60)
    count, size = unpack_from("<H12xH", data, pe + 6)
    base = u32(data, pe + 52)
    start = pe + 24 + size
    result = {}
    for i, (name, rva, raw, _, _) in enumerate(sections(data, start, count)):
        if name in (b".text", b".data", b".rdata"):
            length = u32(data, start + 40 * i + 8)
            result[name] = Region(base + rva, raw[:length], length)
    return result


def anchors(located, parts, metadata=None):
    """Resolve operands from the primary search and optional decoded metadata."""
    # VC6 merged many constants into the writable section. Check both,
    # including the loader's zero-fill, before calling a location unique.
    data = [area for name, area in parts.items() if name in (b".rdata", b".data")]
    entries = defaultdict(set)
    for body, address in located:
        entries[body.entry.key(body.unit)].add(address)
    for name, address in (metadata or {}).items():
        targets = entries["", 0, name]
        if targets and targets != {address}:
            raise ValueError(f"Metadata disagrees with located code for {name}")
        targets.add(address)

    @lru_cache(None)
    def location(blob):
        matches = [pos for area in data for pos in area.positions(blob)]
        return matches[0] if len(matches) == 1 else None

    def resolve(body, address, ref, actual):
        sym = ref.symbol
        key = sym.key(body.unit)
        if sym.section == body.section:
            if sym.value >= len(body.code):
                raise ValueError("invalid local code target")
            return Evidence.ANCHORED, address + sym.value
        if len(entries[key]) == 1:
            return Evidence.ANCHORED, next(iter(entries[key]))
        if ref.literal is not None:
            if not any(area.contains(actual - sym.value, ref.literal) for area in data):
                return Evidence.CHANGED_DATA, None
            first = location(ref.literal)
            if first is not None:
                return Evidence.ANCHORED, first + sym.value
            return Evidence.REPEATED_DATA, None
        if len(entries[key]) > 1:
            return Evidence.SPLIT, None
        return None, None

    return resolve


def layout_rows(located, parts, names):
    """Count physical operands supporting each field offset and shared base."""
    text, data = parts[b".text"], parts[b".data"]
    fields = defaultdict(dict)
    for body, start in located:
        for ref in body.refs:
            name = ref.symbol.name
            if ref.symbol.storage != 2 or name not in names:
                continue
            base = ref.target(body.code, start, text.raw, text.start)
            if ref.kind != DIR32 or not data.start <= base < data.start + data.size:
                raise ValueError(f"Invalid data reference to {name} in {body.unit}")
            offset = unpack_from("<i", body.code, ref.offset)[0]
            uses = fields[name]
            entry = base, offset, start
            if uses.setdefault(start + ref.offset, entry) != entry:
                raise ValueError(f"Conflicting field identities for {name}")
    for name, uses in sorted(fields.items()):
        bases, offsets, starts = zip(*uses.values())
        if len(set(bases)) != 1:
            raise ValueError(f"Split structure base for {name}")
        counts = sorted(Counter(offsets).items())
        yield [
            name,
            f"0x{bases[0]:08x}",
            len(set(starts)),
            len(uses),
            " ".join(f"{offset}:{n}" for offset, n in counts),
        ]


def audit(located, parts):
    """Classify every masked word, then rebuild the independently anchored bodies."""
    base, text, _ = parts[b".text"]
    resolve = anchors(located, parts)
    uses = defaultdict(lambda: defaultdict(set))
    records = []
    for body, address in located:
        words = []
        for ref in body.refs:
            actual = ref.target(body.code, address, text, base)
            uses[ref.symbol.key(body.unit)][actual].add(address)
            words.append((ref, actual))
        records.append((body, address, words))

    def evidence(body, address, ref, actual):
        level, expected = resolve(body, address, ref, actual)
        if level is not None:
            return level, expected
        key = ref.symbol.key(body.unit)
        if len(uses[key]) > 1:
            return Evidence.SPLIT, None
        if len(uses[key][actual]) > 1:
            return Evidence.CORROBORATED, None
        return Evidence.SINGLE, None

    issues = {}
    counts = Counter()
    results = {}
    for body, address, words in records:
        worst = Evidence.FIXED
        linked = bytearray(body.code)
        for ref, observed in words:
            level, expected = evidence(body, address, ref, observed)
            if expected is not None:
                ref.apply(linked, address, expected)
                if expected != observed:
                    level = Evidence.CONTRADICTION
            if level >= Evidence.SPLIT:
                # Show one site per competing inference and every concrete
                # contradiction. Decorated strings can contain __DATE__, so
                # identify changed literals by the referring instruction.
                key = ref.symbol.key(body.unit)
                group = key
                if level != Evidence.SPLIT:
                    label = "<literal>" if level == Evidence.CHANGED_DATA else key[2]
                    group = (body.unit, address + ref.offset, label)
                issues.setdefault(
                    (level, group, observed, expected),
                    (
                        body.unit,
                        body.entry.name,
                        address,
                        ref.offset,
                        len(uses[key][observed]),
                    ),
                )
            counts[level] += 1
            worst = max(worst, level)
        if worst <= Evidence.ANCHORED:
            start = address - base
            if start < 0 or linked != text[start : start + len(linked)]:
                raise ValueError(f"relinked bytes differ for {body.entry.name}")
        identity = body.unit, body.entry.name
        if identity in results:
            raise ValueError(f"ambiguous candidate: {identity}")
        results[identity] = worst
    return results, counts, issues
