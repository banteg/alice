"""Identify VC9 runtime targets without taking addresses from game callers."""

from collections import defaultdict
from typing import NamedTuple

from call_targets import check_body, destinations
from link_audit import Contribution, code_references, object_parts

DIGEST = "bd9700d126d378f31f32736abc0c88cb08a8e0f0914acb6e2c8cbfd1ab99f411"
HEADER = [
    "build",
    "module",
    "symbol",
    "member",
    "offset",
    "section_bytes",
    "fixed_bytes",
    "address",
    "basis",
    "evidence",
    "game_starts",
    "game_operands",
]


class Location(NamedTuple):
    address: int
    basis: str
    evidence: tuple = ()


def agrees(body, address, text, fixups, known):
    """Check all fixed bytes, local targets and previously located runtime code."""
    seen = {}

    def resolve(f, start, r, actual):
        sym = r.symbol
        if sym.section == f.section:
            return None, start + sym.value
        if sym.storage == 2 and sym.name in known:
            return None, known[sym.name].address
        # Even for unmapped data a repeated symbol must have a common base.
        key = sym.key(f.unit)
        if key not in seen:
            seen[key] = actual
            return None, None
        return None, seen[key]

    return check_body(body, address, text, resolve, fixups) in ("equal", "unresolved")


def linked_start(body, text, fixups, known):
    """Search again once an external runtime operand has an independent address."""
    targets = {
        r.symbol.name
        for r in body.refs
        if r.symbol.storage == 2
        and r.symbol.section != body.section
        and r.symbol.name in known
    }
    size, fixed, _ = body.signature()
    # Some x87 dispatch pairs have just four one-byte opcodes. Require
    # both branches to be independently known in that case.
    if not targets or not fixed or (len(fixed[0][1]) < 2 and len(targets) < 2):
        return None
    offset, anchor = fixed[0]
    match = None
    pos = -1
    while (pos := text.raw.find(anchor, pos + 1)) >= 0:
        start = pos - offset
        if not 0 <= start <= len(text.raw) - size:
            continue
        if not all(text.raw.startswith(blob, start + i) for i, blob in fixed):
            continue
        addr = start + text.start
        if agrees(body, addr, text, fixups, known):
            if match is not None:
                return None
            match = Location(addr, "linked", tuple(sorted(targets)))
    return match


def reached(body, offset, votes, text, fixups, known):
    """Require at least two distinct, unambiguous callers in the runtime itself."""
    if not votes or len(votes) != 1:
        return None
    ((address, callers),) = votes.items()
    start = address - offset
    if len(callers) < 2 or any(start <= a < start + len(body.code) for a in callers):
        return None
    if not agrees(body, start, text, fixups, known):
        return None
    return Location(start, "callers", tuple(f"0x{x:08x}" for x in sorted(callers)))


class Runtime:
    def __init__(self, members):
        definitions = defaultdict(list)
        self.sections = []
        for unit, obj in members:
            if obj[:2] != b"\x4c\x01":
                continue
            symbols, parts = object_parts(obj)
            names = defaultdict(list)
            for sym in symbols.values():
                if sym.storage == 2 and sym.section > 0:
                    names[sym.section].append(sym)
            for i, (segment, _, code, _, _) in enumerate(parts, 1):
                if segment != b".text" or not code or not names[i]:
                    continue
                # Thread-local destructor storage uses SECREL operands, which
                # the Alice image comparator does not model.
                if unit == "tlsdtor.obj":
                    continue
                refs = code_references(obj, symbols, parts, i)
                body = Contribution(unit, i, names[i][0], code, refs)
                self.sections.append((body, names[i]))
                for sym in names[i]:
                    if sym.value >= len(code):
                        raise ValueError(f"Invalid runtime offset for {sym.name}")
                    definitions[sym.name].append((body, sym.value))
        # Multiple definitions of the same inline routine cannot act as a
        # unique symbol witness, even when one copy has a stronger match.
        self.definitions = {
            k: items[0] for k, items in definitions.items() if len(items) == 1
        }

    def locate(self, requested, text, find, fixups):
        initial = {}
        candidates = []
        for body, names in self.sections:
            start = find(*body.signature())
            if not isinstance(start, int):
                continue
            candidates.append((body, names, start))
            for s in names:
                if s.name in self.definitions:
                    initial[s.name] = Location(start + s.value, "unique")
        known = {}
        matched = []
        for body, names, start in candidates:
            if not agrees(body, start, text, fixups, initial):
                continue
            matched.append((body, start))
            for s in names:
                if s.name in initial:
                    known[s.name] = initial[s.name]

        # Only original library code may supply an address. Freeze its votes
        # before following any wrappers, and never let a wrapper vote back.
        votes = destinations(matched, text)
        pending = (self.definitions.keys() & requested) - known.keys()
        queue = list(pending)
        while queue:
            name = queue.pop()
            for r in self.definitions[name][0].refs:
                k = r.symbol.name
                if (
                    r.symbol.storage == 2
                    and k in self.definitions
                    and k not in known
                    and k not in pending
                ):
                    pending.add(k)
                    queue.append(k)
        while pending:
            additions = {}
            for name in sorted(pending):
                body, offset = self.definitions[name]
                hit = linked_start(body, text, fixups, known)
                calls = reached(
                    body, offset, votes.get(("", 0, name)), text, fixups, known
                )
                if hit and calls and hit.address != calls.address:
                    raise ValueError(f"Conflicting library targets for {name}")
                if source := hit or calls:
                    additions[name] = source._replace(address=source.address + offset)
            if not additions:
                break
            known.update(additions)
            pending.difference_update(additions)
        return known

    def verify(self, module, located, text, find, fixups, metadata, writer):
        uses = defaultdict(dict)
        for body, start in located:
            for r in body.refs:
                sym = r.symbol
                if sym.storage != 2 or sym.section or sym.name not in self.definitions:
                    continue
                actual = r.target(body.code, start, text.raw, text.start)
                site = start + r.offset
                if uses[sym.name].setdefault(site, (start, actual)) != (start, actual):
                    raise ValueError(f"Ambiguous reference to {sym.name} at {site:#x}")
        known = self.locate(uses.keys(), text, find, fixups)
        for name, sites in sorted(uses.items()):
            body, offset = self.definitions[name]
            hit = known.get(name)
            if hit:
                if {a for _, a in sites.values()} != {hit.address}:
                    raise ValueError(f"Game operand disagrees with runtime {name}")
                metadata.bind(name, hit.address)
            writer.writerow(
                [
                    "win-2011",
                    module,
                    name,
                    body.unit,
                    offset,
                    len(body.code),
                    len(body.code) - 4 * len(body.refs),
                    f"0x{hit.address:08x}" if hit else "-",
                    hit.basis if hit else "unresolved",
                    " ".join(hit.evidence) if hit and hit.evidence else "-",
                    len({s for s, _ in sites.values()}),
                    len(sites),
                ]
            )
