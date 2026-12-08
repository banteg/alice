"""Locate 32-bit virtual tables from MSVC RTTI or Alice's own class records."""

from collections import Counter, defaultdict
from struct import pack, unpack_from
from typing import NamedTuple

from call_targets import check_body
from link_audit import anchors, object_parts
from probe_pmove import DIR32, REL32, u32

TABLE_HEADER = [
    "build",
    "module",
    "table",
    "address",
    "boundary",
    "locator",
    "descriptor",
    "hierarchy",
    "classinfo",
    "getter",
    "references",
    "store",
    "slots",
    "located",
    "equal",
    "unresolved",
    "different",
    "fixups",
    "external",
]
METHOD_HEADER = [
    "build",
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


class Table(NamedTuple):
    address: int | None
    slots: list[tuple[str, int]]
    boundary: str
    locator: int | None = None
    descriptor: int | None = None
    hierarchy: int | None = None
    classinfo: int | None = None
    getter: int | None = None
    references: int | None = None
    store: int | None = None


def record(mapping, symbol, value):
    if mapping.setdefault(symbol, value) != value:
        raise ValueError(f"Inconsistent definitions or locations for {symbol}")


def compiled_tables(objects, *, rtti=True):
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
            if not rtti and descriptor:
                # Exception handling can emit type names even with /GR-.
                continue
            expected = b".rdata" if vtable else b".data" if descriptor else b".rdata$r"
            if (
                section != expected
                or sym.value != (4 if vtable and rtti else 0)
                or (not rtti and not vtable)
            ):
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
        tables[name] = Table(
            address, slots, "noncode", root, descriptor, info[col.fields[1][1]]
        )
    if blocks.keys() - info.keys():
        raise ValueError("Unvisited RTTI records")
    return info, methods, tables


def factory_store(name, factory, definitions, text, resolve, correct_fixups):
    """Find a table write in the registered factory or its direct constructor."""
    # The factory name for Class uses a shortened MSVC back reference for
    # the return type. Require a single definition for this class either way.
    (symbol,) = (k for k in definitions if k.startswith(f"?_newInstance@{name}@@"))
    ctor = f"??0{name}@@QAE@XZ"
    key = f"??_7{name}@@6B@"
    spans = set()
    address = factory
    for entry in (symbol, ctor):
        (body,) = definitions[entry]
        result = check_body(body, address, text, resolve, correct_fixups)
        if result not in ("equal", "unresolved"):
            raise ValueError(f"Unverified code at {address:#x} for {entry}: {result}")
        spans.add((address, address + len(body.code)))
        # No third hop, symbolic addends or guessed indirect calls. The
        # compiler must identify a single write or the constructor call.
        refs = [r for r in body.refs if r.symbol.name in (key, ctor)]
        if len(refs) != 1:
            break
        (ref,) = refs
        if ref.symbol.storage != 2 or u32(body.code, ref.offset):
            break
        dest = ref.target(body.code, address, text.raw, text.start)
        if ref.kind == DIR32 and ref.symbol.name == key:
            # mov [reg], imm32 or mov [ebp+0], imm32
            prefix = body.code[: ref.offset]
            if not (
                prefix.endswith(b"\xc7\x45\0")
                or (
                    len(prefix) >= 2
                    and prefix[-2] == 0xC7
                    and prefix[-1] in (0, 1, 2, 3, 6, 7)
                )
            ):
                break
            return dest, address + ref.offset, spans
        if (
            entry != symbol
            or ref.symbol.name != ctor
            or ref.kind != REL32
            or not ref.offset
            or body.code[ref.offset - 1] not in (0xE8, 0xE9)
        ):
            break
        address = dest
    raise ValueError(f"Missing direct vtable write for {name}")


def locate_registered(blocks, parts, correct_fixups, classes, disambiguate=None):
    """Follow the first virtual method back to its registered ClassDef."""
    text, const = parts[b".text"], parts[b".rdata"]
    getters = {}
    for name, address in sorted(classes.items()):
        # The x86 getter is mov eax, &ClassInfo followed by ret. The
        # ClassDef address was decoded from the registration, independently
        # of this instruction, the table contents and the code search.
        code = b"\xb8" + pack("<I", address) + b"\xc3"
        getter = unique(text, code, name)
        if not correct_fixups(getter, len(code), [1]):
            raise ValueError(f"Incorrect classinfo fixups for {name}")
        record(getters, getter, name)

    # A derived class can inherit its parent's getter. Count every aligned
    # occurrence before using any other slots. Never pick a candidate because
    # its method bodies compare better.
    references = defaultdict(list)
    for off in range(0, len(const.raw) - 3, 4):
        target = u32(const.raw, off)
        if target in getters:
            references[target].append(const.start + off)
    info, methods, tables = {}, {}, {}
    for getter, name in getters.items():
        key = f"??_7{name}@@6B@"
        block = blocks[key]
        if (
            block.offset
            or not block.fields
            or block.fields[0][1] != f"?classinfo@{name}@@UAEPAVClassDef@@XZ"
            or len(block.data) != 4 * len(block.fields)
            or [off for off, _ in block.fields] != list(range(0, len(block.data), 4))
        ):
            raise ValueError(f"Unexpected classinfo slot layout for {name}")
        locations = references[getter]
        if not locations:
            raise ValueError(f"Missing classinfo pointer for {name}")
        table = Table(
            None,
            [],
            "shared",
            classinfo=classes[name],
            getter=getter,
            references=len(locations),
        )
        if len(locations) == 1:
            (address,) = locations
        elif disambiguate is None:
            tables[key] = table
            continue
        else:
            address, store = disambiguate(name)
            if address not in locations:
                raise ValueError(f"Factory and classinfo disagree on {name}")
            table = table._replace(store=store)
        record(info, key, address)
        slots = read_block(block, const, address, correct_fixups)
        for index, (symbol, target) in enumerate(slots):
            if not 0 <= target - text.start < len(text.raw):
                raise ValueError(f"Invalid method address in {key}")
            if index and target in getters:
                raise ValueError(f"Class table overlaps another getter in {key}")
            record(methods, symbol, target)
        # Adjacent tables lack an RTTI header. A further code pointer could
        # start an unregistered table or extend this one. Report that boundary
        # as open and never read past the slots present in the object.
        end = address - const.start + len(block.data)
        following = u32(const.raw, end) if end + 4 <= len(const.raw) else 0
        boundary = "noncode"
        if following in getters:
            boundary = "getter"
        elif 0 <= following - text.start < text.size:
            boundary = "open"
        tables[key] = table._replace(address=address, slots=slots, boundary=boundary)
    return info, methods, tables


def verify(
    build,
    module,
    objects,
    located,
    parts,
    definitions,
    called,
    fixups,
    registered,
    initializers,
    writer,
    rows,
):
    rtti = build == "win-2011" and module != "cgamex86"
    blocks, weak = compiled_tables(objects, rtti=rtti)
    sources = set()
    if rtti:
        info, methods, tables = locate(blocks, parts, fixups)
    else:
        prior = anchors(located, parts)

        def disambiguate(name):
            address, store, spans = factory_store(
                name,
                registered[name].factory,
                definitions,
                parts[b".text"],
                prior,
                fixups,
            )
            # The instructions that supplied the table address cannot also
            # use that table to resolve their own operands in the final pass.
            sources.update(spans)
            return address, store

        classes = {name: entry.info for name, entry in registered.items()}
        info, methods, tables = locate_registered(
            blocks, parts, fixups, classes, disambiguate
        )
        initializers.update(sources)
    # Keep this layer separate from both the primary search and call votes.
    # Only use method identities from the vtables, never a conjectured weak
    # fallback. The latter gets its own comparison at the observed address.
    resolve = anchors(located, parts, info | methods)
    known = {f.entry.name for f, _ in located if f.entry.storage == 2}
    primary = {a for _, a in located}
    direct = {a for a, _ in called}
    uses = defaultdict(list)
    for name, table in tables.items():
        for index, (method, _) in enumerate(table.slots):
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
            if any(lo < address + size and address < hi for lo, hi in sources):
                raise ValueError(f"Virtual method overlaps a table source: {target}")
        results[name] = verdict
        first, index = uses[name][0]
        earlier = (
            "search" if address in primary else "call" if address in direct else "-"
        )
        rows.writerow(
            [
                build,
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

    def hex_address(address):
        return f"0x{address:08x}" if address is not None else "-"

    for name, table in tables.items():
        grades = Counter(results[s] for s, _ in table.slots)
        writer.writerow(
            [
                build,
                module,
                name,
                hex_address(table.address),
                table.boundary,
                hex_address(table.locator),
                hex_address(table.descriptor),
                hex_address(table.hierarchy),
                hex_address(table.classinfo),
                hex_address(table.getter),
                table.references or "-",
                hex_address(table.store),
                len(table.slots),
                sum(s in known for s, _ in table.slots),
                grades["equal"],
                grades["unresolved"],
                grades["different"],
                grades["fixups"],
                grades["external"],
            ]
        )
    print(
        build,
        module,
        sum(t.address is not None for t in tables.values()),
        "/",
        len(tables),
        "virtual tables,",
        sum(map(len, uses.values())),
        "slots,",
        len(methods),
        "methods,",
        dict(Counter(results.values())),
        flush=True,
    )
    return info, methods
