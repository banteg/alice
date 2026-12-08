"""Verify the 2000 string class directly at the methods named by the linker."""

from collections import Counter

from call_targets import BODY_HEADER
from link_audit import object_parts
from pe_symbols import Image
from probe_pmove import u32

HEADER = [
    "build",
    "module",
    "ordinal",
    "symbol",
    "kind",
    "address",
    "located",
    *BODY_HEADER,
]


def declarations(directives):
    """Class exports carry their exact C++ names, including literal symbols."""
    result = {}
    for token in directives.decode("ascii").split():
        if not token.lower().startswith(("-export:", "/export:")):
            continue
        name, _, flag = token[8:].partition(",")
        if (
            not name.startswith("?")
            or name in result
            or flag.lower() not in ("", "data")
        ):
            raise ValueError(f"Unexpected string export {token!r}")
        result[name] = "data" if flag else "method"
    return result


def exported_data(obj, symbols, sections, name):
    (symbol,) = [sym for sym in symbols.values() if sym.name == name]
    if symbol.section <= 0 or symbol.value or symbol.storage != 2:
        raise ValueError(f"Expected external data for {name}")
    index = symbol.section - 1
    segment, _, raw, _, count = sections[index]
    size = u32(obj, 20 + index * 40 + 16)
    if count or not size:
        raise ValueError(f"Unexpected data relocations or empty export {name}")
    if segment == b".bss" and size == 1 and not raw:
        return bytes(1)
    if segment == b".rdata" and len(raw) == size and name.startswith("??_C@"):
        return raw
    raise ValueError(f"Unexpected data section for {name}")


def verify(build, module, image, objects, located, parts, check, metadata, writer):
    if build == "win-2011":
        return
    obj = dict(objects)["str.cpp"]
    symbols, sections = object_parts(obj)
    (directives,) = [raw for key, _, raw, _, _ in sections if key == b".drectve"]
    declared = declarations(directives)
    exports = {k: v for k, v in Image(image).exports().items() if k.startswith("?")}
    if declared.keys() != exports.keys() or Counter(declared.values()) != {
        "method": 48,
        "data": 4,
    }:
        raise ValueError(f"{build} {module} differs from the original string exports")

    primary = {(f.entry.name, address) for f, address in located}
    for name, (ordinal, address) in sorted(
        exports.items(), key=lambda item: item[1].ordinal
    ):
        kind = declared[name]
        if kind == "data":
            blob = exported_data(obj, symbols, sections, name)
            if not parts[b".data"].contains(address, blob):
                raise ValueError(f"Exported data changed for {name}")
            result = len(blob), "data", "-"
            metadata.bind(name, address)
        else:
            result = check(name, address)
            if result[1] not in ("equal", "unresolved"):
                raise ValueError(f"{build} {module} {name}: {result}")
            metadata.bind(name, address, entry="export")
        writer.writerow(
            [
                build,
                module,
                ordinal,
                name,
                kind,
                f"0x{address:08x}",
                int((name, address) in primary),
                *result,
            ]
        )
