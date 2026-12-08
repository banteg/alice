"""Identify VC6 runtime entries called by the linker's named string exports."""

import csv
from collections import defaultdict
from hashlib import sha256
from typing import NamedTuple

from call_targets import destinations
from link_audit import contributions
from probe_pmove import ROOT, u32

NEW, DELETE = "??2@YAPAXI@Z", "??3@YAXPAX@Z"
DELEGATES = {NEW: "__nh_malloc", DELETE: "_free"}
HEADER = [
    "build",
    "module",
    "symbol",
    "address",
    "bytes",
    "via",
    "sources",
    "relative_targets",
    "absolute_targets",
    "other_references",
]


def addresses(values):
    return " ".join(f"0x{a:08x}" for a in values) or "-"


def calls(raw, start, offsets):
    return tuple((u32(raw, i) + start + i + 4) & 0xFFFFFFFF for i in offsets)


class Shape(NamedTuple):
    size: int
    relative: tuple[int, ...]
    absolute: tuple[int, ...]
    digest: str

    def check(self, text, start, fixups, delegate=None):
        """Check the fingerprint, all fixups and uniqueness in this image."""
        pos = start - text.start
        if not 0 <= pos <= len(text.raw) - self.size or not fixups(
            start, self.size, list(self.absolute)
        ):
            raise ValueError(f"Unexpected VC6 extent or fixups at {start:#x}")
        raw = text.raw[pos : pos + self.size]
        normalized = bytearray(raw)
        fixed = []
        end = 0
        for i in sorted(self.relative + self.absolute):
            if i < end or i + 4 > self.size:
                raise ValueError("Overlapping or invalid VC6 operands")
            if i in self.relative and (not i or raw[i - 1] != 0xE8):
                raise ValueError(f"Expected VC6 direct call at {start + i:#x}")
            if i > end:
                fixed.append((end, raw[end:i]))
            normalized[i : i + 4] = bytes(4)
            end = i + 4
        if end < self.size:
            fixed.append((end, raw[end:]))
        if not fixed or sha256(normalized).hexdigest() != self.digest:
            raise ValueError(f"Changed VC6 instructions at {start:#x}")
        targets = calls(raw, start, self.relative)
        if any(not 0 <= a - text.start < len(text.raw) for a in targets):
            raise ValueError(f"VC6 call outside text at {start:#x}")

        # Several two-instruction wrappers have identical fixed bytes.
        # An allocation wrapper must also reach its unique delegate.
        offset, anchor = max(fixed, key=lambda item: len(item[1]))
        hits = []
        i = 0
        while (i := text.raw.find(anchor, i)) >= 0:
            p = i - offset
            i += 1
            if not 0 <= p <= len(text.raw) - self.size:
                continue
            if not all(text.raw.startswith(blob, p + k) for k, blob in fixed):
                continue
            if delegate is not None and calls(
                text.raw[p : p + self.size], text.start + p, self.relative
            ) != (delegate,):
                continue
            hits.append(text.start + p)
        if hits != [start]:
            raise ValueError(f"Ambiguous VC6 entry at {start:#x}")
        return targets, tuple(u32(raw, i) for i in self.absolute)


def shapes():
    def offsets(field):
        return () if field == "-" else tuple(map(int, field.split(",")))

    with (ROOT / "decomp/vc6-runtime.tsv").open() as stream:
        return {
            row["symbol"]: Shape(
                int(row["bytes"]),
                offsets(row["calls"]),
                offsets(row["absolute"]),
                row["sha256"],
            )
            for row in csv.DictReader(stream, delimiter="\t")
        }


def entries(witnesses, text, fixups, patterns):
    votes = destinations(witnesses, text)
    result = {}
    for name in sorted(patterns.keys() - set(DELEGATES.values())):
        options = votes.get(("", 0, name), {})
        if len(options) != 1:
            raise ValueError(f"Missing or conflicting export calls to {name}")
        ((address, sources),) = options.items()
        pattern = patterns[name]
        delegate = None
        if name in DELEGATES:
            helper = DELEGATES[name]
            pos = address - text.start
            if not 0 <= pos <= len(text.raw) - pattern.size or len(sources) < 2:
                raise ValueError(f"Insufficient VC6 wrapper evidence for {name}")
            (delegate,) = calls(
                text.raw[pos : pos + pattern.size], address, pattern.relative
            )
            fields = patterns[helper].check(text, delegate, fixups)
            result[helper] = delegate, name, [address], *fields
        fields = pattern.check(text, address, fixups, delegate)
        result[name] = address, "export", sorted(sources), *fields
    return result


def crosscheck(found):
    def links(name):
        return found[name][3]

    if (
        links("_sprintf") != links("_vsprintf")
        or links("_tolower")[::2] != links("_toupper")[::2]
        or found["_tolower"][4] != found["_toupper"][4]
        or links("_free")[::3] != links("_tolower")[::2]
        or links("_free")[3] != links("_free")[4]
    ):
        raise ValueError("Inconsistent VC6 formatting or locking targets")


def verify(build, module, obj, located, text, fixups, metadata, writer):
    # string_exports.verify has already checked the complete fixed instructions
    # and available fixups at the 48 PE-named entries. Only these may vote.
    witnesses = [
        (f, metadata.addresses[f.entry.name])
        for f in contributions("str.cpp", obj)
        if metadata.entries.get(f.entry.name) == "export"
    ]
    if len(witnesses) != 48:
        raise ValueError("Expected 48 VC6 string export bodies")
    patterns = shapes()
    found = entries(witnesses, text, fixups, patterns)
    crosscheck(found)
    sources = {
        a for _, via, starts, _, _ in found.values() if via == "export" for a in starts
    }
    spans = {(a, a + len(f.code)) for f, a in witnesses if a in sources}
    # Never let a method that supplied a runtime address certify itself.
    metadata.initializers.update(spans)
    other = defaultdict(set)
    for f, start in located:
        for ref in f.refs:
            sym = ref.symbol
            if sym.storage != 2 or sym.name not in found:
                continue
            if ref.target(f.code, start, text.raw, text.start) != found[sym.name][0]:
                raise ValueError(f"Conflicting game reference to {sym.name}")
            if not any(lo < start + len(f.code) and start < hi for lo, hi in spans):
                other[sym.name].add(start + ref.offset)
    for name, (a, via, starts, relative, absolute) in sorted(found.items()):
        metadata.bind(name, a)
        writer.writerow(
            [
                build,
                module,
                name,
                f"0x{a:08x}",
                patterns[name].size,
                via,
                addresses(starts),
                addresses(relative),
                addresses(absolute),
                len(other[name]),
            ]
        )
