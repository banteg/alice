"""Reconstruct Player response arrays, including VC6's runtime stores."""

import re
from collections import defaultdict
from struct import pack, unpack_from

from link_audit import object_parts
from probe_pmove import DIR32, u32

TABLE = "?Responses@Player@@2PAU?$ResponseDef@VPlayer@@@@A"


def declarations(folder):
    # Most game events use EV_ names. Window events also include W_ names
    # and static class members such as UIFloatingWindow::W_ClosePressed.
    result = defaultdict(set)
    for path in folder.glob("*.cpp"):
        for key, name in re.findall(
            rb'\bEvent\s+((?:\w+::)?\w+)\s*\(\s*"([^"]+)"', path.read_bytes()
        ):
            result[key.decode()].add(name.decode("ascii"))
    return result


def constructors(text, data):
    # push event name; mov ecx, &event; call Event::Event
    result = defaultdict(set)
    for m in re.finditer(rb"\x68(.{4})\xb9(.{4})\xe8(.{4})", text.raw, re.DOTALL):
        offset = u32(m[1], 0) - data.start
        if not 0 <= offset < len(data.raw):
            continue
        end = data.raw.find(b"\0", offset, offset + 128)
        if end <= offset:
            continue
        name = data.raw[offset:end]
        if name.isascii():
            target = (text.start + m.end() + u32(m[3], 0)) & 0xFFFFFFFF
            result[u32(m[2], 0)].add((name.decode(), target))
    return result


def static_base(fields, names, calls, data):
    """Find the VC9 array using only the ordered event names and terminator."""
    expected = []
    for pos in range(0, len(fields) * 4, 8):
        identifier = fields[pos].removeprefix("?").split("@")[0]
        (name,) = names[identifier]
        expected.append(name)
    objects = {
        addr: next(iter(matches))[0]
        for addr, matches in calls.items()
        if len(matches) == 1
    }
    starts = []
    for event, name in objects.items():
        if name != expected[0]:
            continue
        needle = pack("<I", event)
        offset = 0
        while (pos := data.raw.find(needle, offset)) >= 0:
            offset = pos + 1
            end = pos + len(expected) * 8
            if pos % 4 or data.raw[end : end + 8] != bytes(8):
                continue
            if all(
                objects.get(u32(data.raw, pos + i * 8)) == n
                for i, n in enumerate(expected)
            ):
                starts.append(data.start + pos)
    if len(starts) != 1:
        raise ValueError(f"Expected one Player event array, got {starts}")
    return starts[0]


def response_words(obj, initializer, text, data, names, calls):
    """Collect every event pointer and member function in table order."""
    symbols, sections = object_parts(obj)
    (table,) = [s for s in symbols.values() if s.name == TABLE and s.section > 0]
    name, _, raw, relocations, count = sections[table.section - 1]
    if name != b".data":
        raise ValueError("Expected initialized player response data")
    size = len(raw) - table.value
    static = {}
    # VC6 emits the first part as static data. It then switches to an
    # initializer in the middle of the Holster event/handler pair.
    for i in range(count):
        offset, index, kind = unpack_from("<IIH", obj, relocations + i * 10)
        pos = offset - table.value
        if pos < 0:
            continue
        if kind != DIR32 or u32(raw, offset) or pos in static:
            raise ValueError("Unexpected static player response relocation")
        static[pos] = symbols[index].name
    if sorted(static) != list(range(0, 4 * len(static), 4)):
        raise ValueError("Gap in static player responses")
    if initializer is None:
        base = static_base(static, names, calls, data)
    else:
        body, address = initializer
        stores = [r for r in body.refs if r.symbol.name == TABLE]
        (base,) = {r.target(body.code, address, text.raw, text.start) for r in stores}
    if not 0 <= base - data.start <= len(data.raw) - size:
        raise ValueError("Player response table outside .data")
    fields = {
        pos: (name, u32(data.raw, base - data.start + pos))
        for pos, name in static.items()
    }
    start = len(fields) * 4
    if start > size - 8 or size % 8:
        raise ValueError("Bad player response table size")
    if not data.contains(base + start, bytes(size - start)):
        raise ValueError("Expected empty response slots before initialization")
    if initializer is None:
        if size != start + 8:
            raise ValueError("Missing static player responses")
        return base, fields
    if [u32(body.code, r.offset) for r in stores] != list(range(start, size, 4)):
        raise ValueError("Overlapping or out-of-order player response stores")
    values = {r.offset: r for r in body.refs if r.symbol.name != TABLE}
    for r in stores[:-2]:
        pos = u32(body.code, r.offset)
        if r.kind != DIR32:
            raise ValueError("Expected absolute destination of player response store")
        value = values.pop(r.offset + 4)
        if value.kind != DIR32 or u32(body.code, value.offset):
            raise ValueError("Unexpected event or handler pointer addend")
        fields[pos] = (
            value.symbol.name,
            value.target(body.code, address, text.raw, text.start),
        )
    if values or len(fields) * 4 != size - 8 or len(fields) % 2:
        raise ValueError("Incomplete player response table")
    return base, fields


def verify_player_events(build, obj, located, regions, names, writer):
    text, data = regions[b".text"], regions[b".data"]
    initializer = None
    if build.endswith("-2000"):
        (initializer,) = [
            (body, entry)
            for body, entry in located
            if body.unit == "player.cpp"
            and sum(r.symbol.name == TABLE for r in body.refs) > 1
        ]
    calls = constructors(text, data if initializer else regions[b".rdata"])
    base, fields = response_words(obj, initializer, text, data, names, calls)
    known = defaultdict(set)
    for body, address in located:
        if body.entry.storage == 2:
            known[body.entry.name].add(address)
    constructor = set()
    located_count = 0
    for pos in range(0, len(fields) * 4, 8):
        key, event = fields[pos]
        method, callback = fields[pos + 4]
        identifier = key.removeprefix("?").split("@")[0]
        ((name, called),) = calls[event]
        constructor.add(called)
        if names.get(identifier) != {name}:
            raise ValueError(f"{build} player event {identifier} points to {name}")
        if not 0 <= callback - text.start < len(text.raw):
            raise ValueError(f"{build} callback for {name} outside code")
        if known[method] and known[method] != {callback}:
            raise ValueError(
                f"{build} player callback {method} disagrees with its body"
            )
        located_count += bool(known[method])
        writer.writerow(
            [
                build,
                pos // 8,
                name,
                f"0x{event:08x}",
                method.removeprefix("?").split("@")[0],
                f"0x{callback:08x}",
                "located" if known[method] else "observed",
            ]
        )
    count = len(fields) // 2
    if count != (92 if build == "demo-2000" else 103) or len(constructor) != 1:
        raise ValueError(f"Unexpected {build} player event count or constructors")
    print(
        f"{build} Player::Responses at {base:#x}: {count} events, "
        f"{located_count} independently located callbacks",
        flush=True,
    )
