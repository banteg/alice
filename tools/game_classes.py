"""Read ClassDef constructor calls in the original images and comparison objects."""

import re
from collections import defaultdict
from struct import unpack_from
from typing import NamedTuple

from call_targets import BODY_HEADER, check_body
from link_audit import anchors, contributions, object_parts
from probe_pmove import DIR32, REL32, image, u32

# C++ thiscall. Six right-to-left pushes precede mov ecx, &ClassInfo and
# call ClassDef::ClassDef. Small sizes and null class IDs use push imm8.
REGISTER = re.compile(rb"(\x68....|\x6a.)" * 6 + rb"(\xb9....)(\xe8....)", re.DOTALL)
CTOR = "??0ClassDef@@QAE@PBD00PAU?$ResponseDef@VClass@@@@P6APAXXZH@Z"
DEMO_MISSING = {
    "DarkenedLookingGlass",
    "DemonDice",
    "Eyestaff",
    "EyestaffBeam",
    "Jacks",
    "PhantasmAttack",
    "Queen1Attack",
    "RageBox",
    "SlingWeb",
    "SuckEnemy",
    "Summon",
    "cannonball",
}
HEADER = [
    "build",
    "module",
    "class",
    "parent",
    "id",
    "size",
    "initializer",
    "classinfo",
    "responses",
    "factory",
    "factory_check",
    *BODY_HEADER,
]


def reject_missing_classes(located):
    """Exclude names belonging to classes absent from the original demo.

    Only accept an exclusion if another candidate covers the identical span.
    The registration check independently verifies the full class inventory.
    Keep the proposed names and their alternatives available for review.
    """
    keep = []
    rejected = []
    names = defaultdict(set)
    for body, address in located:
        name = body.entry.name
        match = re.fullmatch(r"\?[\w$]+@(\w+)@@.+", name)
        span = address, len(body.code)
        if body.entry.storage == 2 and match and match[1] in DEMO_MISSING:
            rejected.append((body.unit, name, match[1], span))
        else:
            keep.append((body, address))
            names[span].add(name)
    excluded = {}
    for unit, name, owner, span in rejected:
        if not names[span]:
            raise ValueError(f"Unexpected unique body for missing demo class {owner}")
        address, size = span
        excluded[unit, name] = [
            owner,
            f"0x{address:08x}",
            size,
            " ".join(sorted(names[span])),
        ]
    return keep, excluded


class Definition(NamedTuple):
    parent: str
    alias: str | None
    size: int


class Registration(NamedTuple):
    definition: Definition
    init: int
    end: int
    info: int
    table: int
    factory: int


class Compiled(NamedTuple):
    definition: Definition
    factory: str
    table: str


def integer(push):
    # 6a sign extends. All expected sizes are positive.
    return int.from_bytes(push[1:], "little", signed=len(push) == 2)


def string_at(strings, address):
    pos = address - strings.start
    if 0 <= pos < len(strings.raw):
        end = strings.raw.find(b"\0", pos, pos + 128)
        if end > pos and strings.raw[pos:end].isascii():
            return strings.raw[pos:end].decode("ascii")
    raise ValueError(f"Bad class string at {address:#x}")


def registrations(text, data, strings, fixups, ctor):
    found = {}
    for match in REGISTER.finditer(text.raw):
        target = (text.start + match.end() + integer(match[8])) & 0xFFFFFFFF
        if target != ctor:
            continue
        start = text.start + match.start()
        size, factory, table, parent, alias, name, info = map(
            integer, match.groups()[:7]
        )
        pointers = {2, 3, 4, 6, 7} | ({5} if alias else set())
        if any(len(match[i]) != 5 for i in pointers):
            raise ValueError(f"Bad class pointer encoding at {start:#x}")
        offsets = {text.start + match.start(i) + 1 for i in pointers}
        if fixups is not None:
            actual = {p for p in range(start, text.start + match.end()) if p in fixups}
            if offsets != actual:
                raise ValueError(f"Bad class initializer fixups at {start:#x}")
        if not (0 < size and 0 <= factory - text.start < len(text.raw)):
            raise ValueError(f"Bad class size or factory at {start:#x}")
        for address in (table, info):
            if address % 4 or not 0 <= address - data.start <= data.size - 8:
                raise ValueError(f"Bad class data address {address:#x}")
        key = string_at(strings, name)
        if key in found:
            raise ValueError(f"Duplicate {key} registration")
        definition = Definition(
            string_at(strings, parent),
            string_at(strings, alias) if alias else None,
            size,
        )
        found[key] = Registration(
            definition, start, text.start + match.end(), info, table, factory
        )
    return found


def compiled_classes(obj):
    """Read the class size, string literals and symbol identities from COFF."""
    symbols, sections = object_parts(obj)
    for label, _, code, relocations, count in sections:
        if label not in (b".text", b".text$yc") or not (match := REGISTER.match(code)):
            continue
        refs = {}
        for j in range(count):
            off, index, kind = unpack_from("<IIH", obj, relocations + j * 10)
            refs[off] = (kind, symbols[index])
        if not any(sym.name == CTOR for _, sym in refs.values()):
            continue

        yield compiled_entry(match, refs, sections)


def compiled_entry(match, refs, sections):
    def operand(i, kind=DIR32):
        actual, sym = refs[match.start(i) + 1]
        if kind != actual or len(match[i]) != 5 or integer(match[i]):
            raise ValueError(f"Unexpected registration operand for {sym.name}")
        if i in (2, 3, 7) and sym.storage != 2:
            raise ValueError(f"Expected an external class symbol for {sym.name}")
        return sym

    def literal(i):
        sym = operand(i)
        if sym.section <= 0:
            raise ValueError(f"Undefined class literal {sym.name}")
        section, _, data, _, nr = sections[sym.section - 1]
        if data[-1:] != b"\0" or section != b".rdata" or nr or sym.value:
            raise ValueError(f"Bad class literal {sym.name}")
        return data[:-1].decode("ascii")

    name = literal(6)
    factory, table = operand(2).name, operand(3).name
    if not (
        factory.startswith(f"?_newInstance@{name}@@")
        and table.startswith(f"?Responses@{name}@@")
        and operand(7).name == f"?ClassInfo@{name}@@2VClassDef@@A"
        and operand(8, REL32).name == CTOR
    ):
        raise ValueError(f"Inconsistent class symbols for {name}")
    alias = None if match[5] == b"\x6a\x00" else literal(5)
    return (
        name,
        Compiled(Definition(literal(4), alias, integer(match[1])), factory, table),
    )


def verify_game_constructor(build, obj, located, regions, fixups, factory):
    """Check the short out-of-line constructor against the inlined factory."""
    text = regions[b".text"]
    bodies = {f.entry.name: f for f in contributions("game.cpp", obj)}
    ctor = bodies["??0Game@@QAE@XZ"]
    init = bodies["?Init@Game@@QAEXXZ"]
    create = bodies["?_newInstance@Game@@SAPAVClass@@XZ"]
    if (create, factory) not in located:
        raise ValueError("Unverified Game factory location")
    targets = {
        ref.symbol.name: ref.target(create.code, factory, text.raw, text.start)
        for ref in create.refs
        if ref.symbol.storage == 2
    }
    resolve = anchors(located, regions, targets)

    def matches(body, address):
        def check(start, size, absolute):
            return fixups.intersection(range(start, start + size)) == {
                start + offset for offset in absolute
            }

        return check_body(body, address, text, resolve, check) == "equal"

    # The factory identifies the vtable. Scan PE fixups for stores of this
    # pointer, then require the base constructor, Init call and all fixed bytes.
    table = "??_7Game@@6B@"
    (offset,) = (r.offset for r in ctor.refs if r.symbol.name == table)
    candidates = [
        pos - offset
        for pos in fixups
        if 0 <= pos - text.start <= len(text.raw) - 4
        and u32(text.raw, pos - text.start) == targets[table]
        and matches(ctor, pos - offset)
    ]
    if len(candidates) != 1 or not matches(init, targets[init.entry.name]):
        raise ValueError("Game constructor disagrees with its registered factory")
    print(
        f"{build} Game constructor at {candidates[0]:#x}, {len(ctor.code)} bytes",
        flush=True,
    )


def verify_classes(
    build, module, objects, located, regions, binary, writer, check, metadata
):
    known = defaultdict(set)
    for body, address in located:
        if body.entry.storage == 2:
            known[body.entry.name].add(address)
    (ctor,) = known[CTOR]
    # Fixed-base executables have no relocation directory. Both DLLs do.
    fixups = None if module == "alice" else image(binary)[1]
    classes = registrations(
        regions[b".text"],
        regions[b".data"],
        regions[b".rdata" if build == "win-2011" else b".data"],
        fixups,
        ctor,
    )
    expected = {}
    for _, obj in objects:
        if obj is None:
            continue
        for key, record in compiled_classes(obj):
            if key in expected:
                raise ValueError(f"Duplicate class definition {key}")
            expected[key] = record
    missing = DEMO_MISSING if (build, module) == ("demo-2000", "fgamex86") else set()
    total = {"alice": 59, "cgamex86": 6, "fgamex86": 221}[module]
    if len(expected) != total or expected.keys() - missing != classes.keys():
        raise ValueError(
            f"{build} class inventory changed: {expected.keys() ^ classes.keys()}"
        )
    count = 0
    for name, entry in sorted(classes.items()):
        match = expected[name]
        if entry.definition != match.definition:
            raise ValueError(
                f"{build} {name}: {entry.definition} != {match.definition}"
            )
        parent, alias, size = entry.definition
        if parent != "NULL" and parent not in classes:
            raise ValueError(f"{name}: missing parent {parent}")
        candidate = known[match.factory]
        if candidate and candidate != {entry.factory}:
            raise ValueError(
                f"{build} {name} factory does not match {entry.factory:#x}"
            )
        count += bool(candidate)
        metadata.initializers.add((entry.init, entry.end))
        metadata.bind(f"?ClassInfo@{name}@@2VClassDef@@A", entry.info)
        metadata.bind(match.table, entry.table)
        metadata.bind(match.factory, entry.factory, entry="registration")
        writer.writerow(
            [
                build,
                module,
                name,
                parent,
                alias or "-",
                size,
                f"0x{entry.init:08x}",
                f"0x{entry.info:08x}",
                f"0x{entry.table:08x}",
                f"0x{entry.factory:08x}",
                "located" if candidate else "observed",
                *check(match.factory, entry.factory),
            ]
        )
    print(
        f"{build} {module}: {len(classes)} class registrations, {count} independently located factories",
        flush=True,
    )
    if module == "fgamex86" and build.endswith("-2000"):
        verify_game_constructor(
            build,
            dict(objects)["game.cpp"],
            located,
            regions,
            fixups,
            classes["Game"].factory,
        )
    return classes
