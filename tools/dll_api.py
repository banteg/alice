"""Rebuild the callback maps rooted in the two public Alice DLL entry points."""

from call_targets import BODY_HEADER, check_body
from link_audit import anchors
from pe_symbols import Image
from probe_pmove import DIR32, u32

HEADER = [
    "build",
    "module",
    "export",
    "ordinal",
    "getter",
    "getter_bytes",
    "import_copy",
    "import_address",
    "import_dwords",
    "export_address",
    "field_offset",
    "callback",
    "address",
    "located",
    *BODY_HEADER,
]
GAME_IMPORT = "?gi@@3Ugame_import_t@@A"
GAME_EXPORT = "?globals@@3Ugame_export_t@@A"


def inside(region, base, size):
    return region.start <= base <= region.start + region.size - size


def stores(body, address, text, data, table):
    """Decode C7 05 [table+offset], function and the matching B8 return value."""
    base = None
    returned = False
    fields = {}
    refs = {r.offset: r for r in body.refs}
    for r in body.refs:
        if r.kind != DIR32:
            raise ValueError("Unexpected API getter relocation")
        if r.symbol.name != table:
            continue
        current = r.target(body.code, address, text.raw, text.start)
        offset = u32(body.code, r.offset)
        if base is None:
            base = current
        if current != base or offset % 4 or not inside(data, current + offset, 4):
            raise ValueError(f"Inconsistent {table} base or field at {r.offset:#x}")
        if body.code[r.offset - 1] == 0xB8 and offset == 0 and not returned:
            returned = True
            continue
        if body.code[r.offset - 2 : r.offset] != b"\xc7\x05" or offset in fields:
            raise ValueError(f"Unexpected {table} write")
        value = refs.get(r.offset + 4)
        if value is None:
            fields[offset] = None  # API version, sizeof(gentity_t), error_message
            continue
        if (
            value.symbol.type != 32
            or value.symbol.storage != 2
            or u32(body.code, value.offset)
        ):
            raise ValueError("Expected an unadjusted external function address")
        target = value.target(body.code, address, text.raw, text.start)
        if not inside(text, target, 1):
            raise ValueError(f"Callback outside .text at {target:#x}")
        fields[offset] = value.symbol.name, target
    if not returned:
        raise ValueError(f"No return of {table}")
    return base, {i: f for i, f in fields.items() if f}


def imported(body, address, text, data, symbol, count):
    """The first REP MOVSD copies the incoming API, before any client state reset."""
    code = body.code
    r = body.refs[0]
    dest = r.target(code, address, text.raw, text.start)
    copy = code.find(b"\xf3\xa5")
    size = code.find(b"\xb9" + count.to_bytes(4, "little"))
    if (
        r.kind != DIR32
        or r.symbol.name != symbol
        or r.symbol.storage != 2
        or u32(code, r.offset)
        or code[r.offset - 1] != 0xBF
        or not 0 <= size < r.offset < copy <= r.offset + 9
        or not inside(data, dest, count * 4)
    ):
        raise ValueError(f"Unexpected import copy for {symbol}")
    return dest


def verify(
    build, module, image, definitions, located, parts, fixups, check, metadata, writer
):
    if module not in ("cgamex86", "fgamex86"):
        return
    text, data = parts[b".text"], parts[b".data"]
    resolve = anchors(located, parts)
    primary = {(f.entry.name, a) for f, a in located}
    client = module == "cgamex86"
    export = "GetCGameAPI" if client else "GetGameAPI"
    ordinal, address = Image(image).exports()[export]

    def initializer(name, start):
        (body,) = definitions[name]
        evidence = check_body(body, start, text, resolve, fixups)
        if evidence not in ("unresolved", "equal"):
            raise ValueError(f"{build} {name} at {start:#x}: {evidence}")
        metadata.initializers.add((start, start + len(body.code)))
        return body

    getter = initializer("_" + export, address)
    metadata.bind("_" + export, address)
    table = getter.refs[0].symbol.name if client else GAME_EXPORT
    base, functions = stores(getter, address, text, data, table)
    expected = set(range(0, 28, 4)) if client else {*range(4, 44, 4), *range(56, 84, 4)}
    if (
        functions.keys() != expected
        or len({name for name, _ in functions.values()}) != len(expected)
        or len({target for _, target in functions.values()}) != len(expected)
    ):
        raise ValueError(f"Unexpected {export} callback offsets or aliases")
    if client:
        copy = next(a for name, a in functions.values() if name == "_CG_Init")
        init = initializer("_CG_Init", copy)
        symbol, count = "_cgi", 125
        # Both cleared structures also have independent, named operands in
        # the client initializer. The code above excludes it from the retry.
        for label in ("_cg", "_cgs"):
            targets = {
                r.target(init.code, copy, text.raw, text.start)
                for r in init.refs
                if r.symbol.name == label and r.kind == DIR32
            }
            if len(targets) != 1 or not inside(data, next(iter(targets)), 4):
                raise ValueError(f"Unexpected {label} initialization")
            metadata.bind(label, targets.pop())
    else:
        metadata.bind(table, base)
        copy, init = address, getter
        symbol, count = GAME_IMPORT, 112 if build == "win-2011" else 111
    dest = imported(init, copy, text, data, symbol, count)
    metadata.bind(symbol, dest)
    for offset, (name, target) in sorted(functions.items()):
        result = check(name, target)
        if result[1] not in ("unresolved", "equal"):
            raise ValueError(f"{build} {name} at {target:#x}: {result[1]}")
        metadata.bind(name, target, entry="api")
        writer.writerow(
            [
                build,
                module,
                export,
                ordinal,
                f"0x{address:08x}",
                len(getter.code),
                f"0x{copy:08x}",
                f"0x{dest:08x}",
                count,
                f"0x{base:08x}",
                offset,
                name,
                f"0x{target:08x}",
                int((name, target) in primary),
                *result,
            ]
        )
