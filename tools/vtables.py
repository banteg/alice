"""Locate MSVC's 32-bit virtual tables through the original RTTI, before looking at code."""

from collections import Counter, defaultdict
from struct import pack, unpack_from
from typing import NamedTuple

from call_targets import check_body
from link_audit import anchors, object_parts
from probe_pmove import DIR32, u32

TABLE_HEADER = [
    "module",
    "table",
    "address",
    "locator",
    "descriptor",
    "hierarchy",
    "slots",
    "located",
    "equal",
    "unresolved",
    "different",
    "external",
]
METHOD_HEADER = [
    "module",
    "method",
    "address",
    "first_table",
    "slot",
    "uses",
    "weak_fallback",
    "earlier_start",
    "body_bytes",
    "body_check",
]


class Block(NamedTuple):
    offset: int
    data: bytes
    fields: tuple[tuple[int, str], ...]


def record(mapping, symbol, value):
    if mapping.setdefault(symbol, value) != value:
        raise ValueError(f"Inconsistent definitions or locations for {symbol}")


def compiled_tables(objects):
    """Require all object copies of a table or type record to agree."""
    blocks, weak = {}, {}
    for _, obj in objects:
        if obj is None:
            continue
        symbols, parts = object_parts(obj)
        table = u32(obj, 8)
        for index, sym in symbols.items():
            if sym.storage == 105:  # IMAGE_SYM_CLASS_WEAK_EXTERNAL
                aux = table + (index + 1) * 18
                target, search = unpack_from("<II", obj, aux)
                # SEARCH_LIBRARY can resolve to a different implementation
                # at link time. Keep the fallback explicit in the results.
                if obj[aux - 1] != 1 or search != 2 or symbols[target].storage != 2:
                    raise ValueError(f"Unknown weak external {sym.name}")
                record(weak, sym.name, symbols[target].name)
            if (
                sym.section <= 0
                or sym.storage != 2
                or not sym.name.startswith(("??_R", "??_7"))
            ):
                continue
            section, _, data, rel, count = parts[sym.section - 1]
            vtable = sym.name.startswith("??_7")
            descriptor = sym.name.startswith("??_R0")
            expected = b".rdata" if vtable else b".data" if descriptor else b".rdata$r"
            if section != expected or sym.value != (4 if vtable else 0):
                raise ValueError(f"Unexpected placement of {sym.name}")
            fields = {}
            for i in range(count):
                off, operand, kind = unpack_from("<IIH", obj, rel + 10 * i)
                if (
                    kind != DIR32
                    or off % 4
                    or off in fields
                    or off + 4 > len(data)
                    or u32(data, off)
                    or symbols[operand].storage not in (2, 105)
                ):
                    raise ValueError(f"Unexpected pointer in {sym.name}")
                fields[off] = symbols[operand].name
            block = Block(sym.value, data, tuple(sorted(fields.items())))
            record(blocks, sym.name, block)
    return blocks, weak


def unique(area, blob, symbol):
    matches = list(area.positions(blob))
    if len(matches) != 1:
        raise ValueError(f"Expected one location for {symbol}, found {len(matches)}")
    return matches[0]


def read_block(block, area, address, correct_fixups):
    """Require every fixed byte and the complete PE relocation pattern."""
    start = address - block.offset
    pos = start - area.start
    size = len(block.data)
    if not 0 <= pos <= len(area.raw) - size:
        raise ValueError(f"Type record outside initialized section at {start:#x}")
    if not correct_fixups(start, size, [off for off, _ in block.fields]):
        raise ValueError(f"Incorrect type record fixups at {start:#x}")
    raw = bytearray(area.raw[pos : pos + size])
    pointers = []
    for off, symbol in block.fields:
        pointers.append((symbol, u32(raw, off)))
        raw[off : off + 4] = bytes(4)
    if raw != block.data:
        raise ValueError(f"Incorrect type record bytes at {start:#x}")
    return pointers


def locate(blocks, parts, correct_fixups):
    """Follow the complete object locator, hierarchy and all base descriptors."""
    data, const, text = (parts[k] for k in (b".data", b".rdata", b".text"))
    info, methods, tables = {}, {}, {}

    def visit(name, address):
        if name in info:
            record(info, name, address)
            return
        info[name] = address  # base descriptors point back to their own hierarchy
        if name == "??_7type_info@@6B@":
            if not const.start <= address < const.start + const.size:
                raise ValueError("Invalid type_info table address")
            return
        area = data if name.startswith("??_R0") else const
        for child, target in read_block(blocks[name], area, address, correct_fixups):
            visit(child, target)

    for name, block in blocks.items():
        if name.startswith("??_R0"):
            if block.fields != ((0, "??_7type_info@@6B@"),) or len(block.data) <= 8:
                raise ValueError(f"Unexpected type descriptor for {name}")
            # Locate the decorated name independently of the vtable or methods.
            visit(name, unique(data, block.data[8:], name) - 8)

    for name, block in sorted(blocks.items()):
        if not name.startswith("??_7"):
            continue
        offsets = [off for off, _ in block.fields]
        if (
            block.offset != 4
            or len(offsets) < 2
            or len(block.data) != 4 * len(offsets)
            or offsets != list(range(0, len(block.data), 4))
        ):
            raise ValueError(f"Unexpected vtable format for {name}")
        locator = block.fields[0][1]
        col = blocks[locator]
        if (
            not locator.startswith("??_R4")
            or len(col.data) != 20
            or [off for off, _ in col.fields] != [12, 16]
        ):
            raise ValueError(f"Unexpected complete object locator for {name}")
        descriptor = info[col.fields[0][1]]
        key = col.data[:12] + pack("<I", descriptor)
        root = unique(const, key, locator)
        visit(locator, root)
        # vftable[-1] points to the locator. The first method follows it.
        address = unique(const, pack("<I", root), name) + 4
        record(info, name, address)
        header, *slots = read_block(block, const, address, correct_fixups)
        if header != (locator, root):
            raise ValueError(f"Wrong vtable header for {name}")
        end = address - const.start + len(slots) * 4
        if (
            end + 4 <= len(const.raw)
            and 0 <= u32(const.raw, end) - text.start < text.size
        ):
            raise ValueError(f"Extra method after {name}")
        for symbol, target in slots:
            if not 0 <= target - text.start < text.size:
                raise ValueError(f"Invalid method address in {name}")
            record(methods, symbol, target)
        tables[name] = (address, root, descriptor, info[col.fields[1][1]], slots)
    if blocks.keys() - info.keys():
        raise ValueError("Unvisited RTTI records")
    return info, methods, tables


def verify(module, objects, located, parts, definitions, called, fixups, writer, rows):
    blocks, weak = compiled_tables(objects)
    info, methods, tables = locate(blocks, parts, fixups)
    # Keep this layer separate from both the primary search and call votes.
    # Only use method identities from the vtables, never a conjectured weak
    # fallback. The latter gets its own comparison at the observed address.
    resolve = anchors(located, parts, info | methods)
    known = {f.entry.name for f, _ in located if f.entry.storage == 2}
    primary = {a for _, a in located}
    direct = {a for a, _ in called}
    uses = defaultdict(list)
    for name, (*_, slots) in tables.items():
        for index, (method, _) in enumerate(slots):
            uses[method].append((name, index))
    results = {}
    for name, address in sorted(methods.items()):
        target = name if name in definitions else weak.get(name, name)
        if target == "__purecall":
            size, verdict = "-", "external"
        else:
            outcomes = {
                (len(f.code), check_body(f, address, parts[b".text"], resolve, fixups))
                for f in definitions.get(target, [])
            }
            if len(outcomes) != 1:
                raise ValueError(f"Missing or inconsistent virtual method {target}")
            ((size, verdict),) = outcomes
        results[name] = verdict
        first, index = uses[name][0]
        earlier = (
            "search" if address in primary else "call" if address in direct else "-"
        )
        rows.writerow(
            [
                module,
                name,
                f"0x{address:08x}",
                first,
                index,
                len(uses[name]),
                target if target != name else "-",
                earlier,
                size,
                verdict,
            ]
        )
    for name, (address, locator, descriptor, hierarchy, slots) in tables.items():
        grades = Counter(results[s] for s, _ in slots)
        writer.writerow(
            [
                module,
                name,
                f"0x{address:08x}",
                f"0x{locator:08x}",
                f"0x{descriptor:08x}",
                f"0x{hierarchy:08x}",
                len(slots),
                sum(s in known for s, _ in slots),
                grades["equal"],
                grades["unresolved"],
                grades["different"],
                grades["external"],
            ]
        )
    print(
        module,
        len(tables),
        "virtual tables,",
        sum(map(len, uses.values())),
        "slots,",
        len(methods),
        "methods,",
        dict(Counter(results.values())),
        flush=True,
    )
    return info | methods
