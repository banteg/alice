"""Compare game response tables at the addresses passed to ClassDef."""

import re
from collections import Counter, defaultdict
from struct import unpack_from
from typing import NamedTuple

from call_targets import BODY_HEADER
from link_audit import contributions, object_parts
from player_events import constructors, declarations
from probe_pmove import DIR32, image, u32

HEADER = [
    "build",
    "module",
    "class",
    "slot",
    "event",
    "object",
    "method",
    "callback",
    "target",
    "initializer",
    *BODY_HEADER,
]


class ResponseTable(NamedTuple):
    size: int
    static: dict
    stores: dict


def decode_stores(code, start, operand):
    """Interpret only the straight-line VC6 array initializers, ending in RET."""
    written = {}
    eax = None
    pos = start
    while pos < len(code):
        if code[pos] == 0xC3:
            return written, pos + 1
        if code[pos : pos + 2] == b"\x33\xc0":
            eax = 0
            pos += 2
            continue
        if code[pos] == 0xB8:
            eax = operand(pos + 1, False)
            pos += 5
            continue
        if code[pos] == 0xA3 and eax is not None:
            where, value = operand(pos + 1, True), eax
            pos += 5
        elif code[pos : pos + 2] == b"\xc7\x05":
            where, value = operand(pos + 2, True), operand(pos + 6, False)
            pos += 10
        else:
            raise ValueError(f"Unknown response initializer at offset {pos - start:#x}")
        if where in written or where % 4:
            raise ValueError(f"Bad response store at {where:#x}")
        written[where] = value
    raise ValueError("Unterminated response initializer")


def compiled_stores(body, table):
    refs = {r.offset: r for r in body.refs}

    def read(pos, destination):
        ref = refs.pop(pos)
        value = u32(body.code, pos)
        if ref.kind != DIR32 or ((ref.symbol.name == table) != destination):
            raise ValueError("Unexpected response initializer relocation")
        if destination:
            return value
        if value:
            raise ValueError("Non-zero addend on response value")
        if ref.symbol.storage != 2:
            raise ValueError("Expected external response symbol")
        return ref.symbol.name

    writes, end = decode_stores(body.code, 0, read)
    if refs or body.code[end:].strip(b"\x90\xcc"):
        raise ValueError("Unexpected data after response initializer")
    return writes


def table_fields(obj, parts, symbols, table, stores):
    label, _, raw, reloc, count = parts[table.section - 1]
    if label == b".bss" and not raw and not stores:
        return ResponseTable(8, {}, {})
    if label != b".data":
        raise ValueError("Unexpected response data section")
    begin = table.value
    end = min(
        (
            s.value
            for s in symbols.values()
            if s.section == table.section and s.storage in (2, 3) and s.value > begin
        ),
        default=len(raw),
    )
    size = end - begin
    if size < 8 or size % 8 or raw[begin:end] != bytes(size):
        raise ValueError(f"Bad response storage for {table.name}")
    static = {}
    for j in range(count):
        off, index, kind = unpack_from("<IIH", obj, reloc + 10 * j)
        if begin <= off < end:
            if kind != DIR32 or off % 4 or off - begin in static:
                raise ValueError("Unexpected response relocation")
            if symbols[index].storage != 2:
                raise ValueError("Expected external response symbol")
            static[off - begin] = symbols[index].name
    if stores and (
        sorted(stores) != list(range(min(stores), size, 4))
        or max(static, default=-1) >= min(stores)
    ):
        raise ValueError("Incomplete or overlapping response stores")
    fields = static | stores
    if (
        any(not fields.get(j) for j in range(0, size - 8, 8))
        or fields.get(size - 8)
        or fields.get(size - 4)
    ):
        raise ValueError("Missing event or terminator in compiled array")
    return ResponseTable(size, static, stores)


def compiled_tables(objects):
    tables, thunks = {}, {}
    for unit, obj in objects:
        if obj is None:
            continue
        symbols, sections = object_parts(obj)
        initializers = {}
        for body in contributions(unit, obj):
            if body.entry.name.startswith("??_9") and (
                body.refs or thunks.setdefault(body.entry.name, body.code) != body.code
            ):
                raise ValueError(f"Inconsistent virtual thunk {body.entry.name}")
            targets = Counter(
                r.symbol.name
                for r in body.refs
                if r.symbol.name.startswith("?Responses@")
            )
            for key, n in targets.items():
                if n > 1:
                    if key in initializers:
                        raise ValueError(f"Duplicate initializer for {key}")
                    initializers[key] = compiled_stores(body, key)
        for sym in symbols.values():
            if sym.section <= 0 or not sym.name.startswith("?Responses@"):
                continue
            name = sym.name.split("@")[1]
            if name in tables:
                raise ValueError(f"Duplicate {name} response table")
            tables[name] = table_fields(
                obj, sections, symbols, sym, initializers.pop(sym.name, {})
            )
        if initializers:
            raise ValueError(f"Undefined response table in {unit}")
    return tables, thunks


def destinations(text, fixups):
    """Index absolute stores in code by their original destination."""
    sites = defaultdict(list)
    if fixups is None:
        # The fixed-base engine has no HIGHLOW directory. Find all possible
        # operands including overlapping ones. Require a unique site for
        # each address before interpreting the entire initializer below.
        fixups = (
            text.start + match.start()
            for match in re.finditer(rb"(?<=\xc7\x05)|(?<=\xa3)", text.raw)
        )
    for address in fixups:
        pos = address - text.start
        if 2 <= pos <= len(text.raw) - 4 and (
            text.raw[pos - 2 : pos] == b"\xc7\x05" or text.raw[pos - 1] == 0xA3
        ):
            sites[u32(text.raw, pos)].append(address)
    return sites


def original_stores(text, fixups, sites, offsets, base):
    def read(pos, destination):
        address = u32(text.raw, pos)
        if fixups is not None and (destination or bool(address)) != (
            pos + text.start in fixups
        ):
            raise ValueError("Response operand disagrees with PE fixups")
        return address

    addresses = {base + off for off in offsets}
    if any(len(sites.get(a, ())) != 1 for a in addresses):
        raise ValueError(f"Missing or competing stores for {base:#x}")
    # All of these VC6 initializers start on a 16-byte boundary and issue
    # their first absolute store in the first 16 bytes.
    entry = min(sites[a][0] for a in addresses) & ~15
    writes, end = decode_stores(text.raw, entry - text.start, read)
    if writes.keys() != addresses:
        raise ValueError(f"Unexpected response destinations at {entry:#x}")
    return {a - base: v for a, v in writes.items()}, (entry, text.start + end)


def table_words(text, data, fixups, sites, table, base, *, shared_end=False):
    """Require the original static pointers and zero-filled tail before any writes."""
    end = table.size - (8 if shared_end else 0)
    if not 0 <= base - data.start <= data.size - end:
        raise ValueError(f"Response data outside image at {base:#x}")
    words = {}
    for offset in range(0, end, 4):
        address = base + offset
        pointer = offset in table.static
        if fixups is not None and (address in fixups) != pointer:
            raise ValueError(f"Unexpected response table fixup at {address:#x}")
        if pointer:
            words[offset] = u32(data.raw, address - data.start)
        elif not data.contains(address, bytes(4)):
            raise ValueError(f"Expected zero word at {address:#x}")
    entry = None
    if table.stores:
        values, entry = original_stores(text, fixups, sites, table.stores, base)
        words.update(values)
    if words.get(table.size - 8) or words.get(table.size - 4):
        raise ValueError("Missing response terminator")
    return words, entry


def verify_callback(method, address, known, thunks, text):
    if not method:
        if address:
            raise ValueError(f"Unexpected handler at {address:#x}")
        return "-", "null"
    if not 0 <= address - text.start < len(text.raw):
        raise ValueError(f"Callback {method} outside .text")
    if method.startswith("??_9"):
        # Read the actual thunk from the compiler. Require its full bytes at
        # the target, including the displacement selecting the vtable slot.
        thunk = thunks[method]
        if not text.contains(address, thunk) or not (
            (len(thunk) == 5 and thunk.startswith(b"\x8b\x01\xff\x60"))
            or (len(thunk) == 8 and thunk.startswith(b"\x8b\x01\xff\xa0"))
        ):
            raise ValueError(f"Virtual dispatch differs for {method} at {address:#x}")
        slot = int.from_bytes(thunk[4:], "little", signed=True)
        if slot < 0 or slot % 4:
            raise ValueError(f"Bad virtual displacement for {method}")
        return f"vtable+{slot:#x}", "thunk"
    candidates = known.get(method)
    if candidates and candidates != {address}:
        raise ValueError(f"Callback {method} disagrees with {address:#x}")
    member, owner = method.removeprefix("?").split("@")[:2]
    return f"{owner}::{member}", "located" if candidates else "observed"


def event_name(symbol):
    fields = symbol.removeprefix("?").split("@@", 1)[0].split("@")
    return "::".join(reversed(fields))


def verify_events(
    build,
    module,
    root,
    objects,
    located,
    regions,
    binary,
    classes,
    writer,
    check,
    metadata,
):
    tables, thunks = compiled_tables(objects)
    text, data = regions[b".text"], regions[b".data"]
    fixups = None if module == "alice" else image(binary)[1]
    sites = destinations(text, fixups)
    folder = {"alice": "qcommon", "cgamex86": "cgame", "fgamex86": "fgame"}[module]
    names = declarations(root / folder)
    for key, events in declarations(root / "common").items():
        names[key].update(events)
    calls = constructors(text, regions[b".rdata"] if build == "win-2011" else data)
    known = defaultdict(set)
    for body, address in located:
        if body.entry.storage == 2:
            known[body.entry.name].add(address)

    results = Counter()
    ctors = set()
    initializers = set()
    for key, reg in sorted(classes.items()):
        table = tables[key]
        base = reg.table
        # In both VC6 images the very next pair is the first registration
        # of PuffDaddy. Count each physical slot once. The native game keeps
        # the independent null terminator added in 2011.
        shared = key == "Emitter" and build.endswith("-2000")
        if shared and base + table.size - 8 != classes["PuffDaddy"].table:
            raise ValueError("Expected adjacent 2000 Emitter and PuffDaddy tables")
        words, initializer = table_words(
            text, data, fixups, sites, table, base, shared_end=shared
        )
        if initializer is not None:
            metadata.initializers.add(initializer)
            initializers.add(initializer)
        expected = table.static | table.stores
        for pos in range(0, table.size - 8, 8):
            obj = words[pos]
            callback = words.get(pos + 4, 0)
            identifier = event_name(expected[pos])
            ((event, ctor),) = calls[obj]
            ctors.add(ctor)
            if names.get(identifier) != {event}:
                raise ValueError(f"{build} {key}: {identifier} points to {event}")
            method, verdict = verify_callback(
                expected.get(pos + 4), callback, known, thunks, text
            )
            metadata.bind(expected[pos], obj)
            if callback:
                metadata.bind(expected[pos + 4], callback, entry="registration")
            results[verdict] += 1
            writer.writerow(
                [
                    build,
                    module,
                    key,
                    pos // 8,
                    event,
                    f"0x{obj:08x}",
                    method,
                    f"0x{callback:08x}",
                    verdict,
                    f"0x{initializer[0]:08x}" if pos + 4 in table.stores else "-",
                    *check(expected.get(pos + 4), callback),
                ]
            )
    count = sum(results.values())
    if len(ctors) != 1 or (
        known["??0Event@@QAE@PBDH000@Z"] and ctors != known["??0Event@@QAE@PBDH000@Z"]
    ):
        raise ValueError(f"Inconsistent Event constructors in {build}")
    expected = {
        "alice": (300, 4) if build == "demo-2000" else (302, 0),
        "cgamex86": (113, 0),
        "fgamex86": (
            1337 if build == "demo-2000" else 1385,
            0 if build == "win-2011" else 18,
        ),
    }[module]
    if (count, len(initializers)) != expected:
        raise ValueError(
            f"Unexpected response count or runtime initialization in {build}"
        )
    print(
        f"{build} {module}: {count} responses, {len(initializers)} initializers, {dict(results)}",
        flush=True,
    )
