"""Check the original games' IAT slots against i386 SDK import libraries."""

import argparse
import json
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from struct import pack, unpack_from

from pe_symbols import Image
from probe_pmove import ROOT, verify

PINS = json.loads((ROOT / "decomp/imports.json").read_text())
HEADER = [
    "build",
    "module",
    "dll",
    "lookup",
    "symbol",
    "slot",
    "jumps",
    "slot_references",
    "jump_references",
]


def short_import(data):
    """Read an i386 IMPORT_OBJECT_HEADER and its two trailing ASCII names."""
    if not data.startswith(b"\0\0\xff\xff"):
        return None
    version, arch, _, length, hint, kind = unpack_from("<HHIIHH", data, 4)
    if (
        version
        or arch != 0x14C
        or length != len(data) - 20
        or kind not in (0, 4, 8, 12)
        or not data.endswith(b"\0")
    ):
        raise ValueError("Expected an i386 short code import")
    name, library = data[20:-1].decode("ascii").split("\0")
    if not name or not library:
        raise ValueError("Empty import name")
    if kind == 0:
        target = hint
    elif kind == 4:
        target = name
    else:
        target = name[1:] if name[0] in "_?@" else name
        if kind == 12:
            target = target.split("@", 1)[0]
    return (library.lower(), target), name


def sdk_symbols(directory, archive_members):
    result = defaultdict(set)
    for filename, digest in PINS["libraries"].items():
        lib = verify((directory / filename).read_bytes(), digest, filename)
        for member, data in archive_members(lib):
            if record := short_import(data):
                key, name = record
                if member.lower() != key[0]:
                    raise ValueError(f"Unexpected import library member {member}")
                result[key].add(name)
    # The SDK describes the calling convention, but ships a different
    # version of XInput. Take the ordinal only from matching DLL exports.
    versions = PINS["xinput1_3.dll"]
    if len(versions) < 2 or {v.get("XInputGetState") for v in versions.values()} != {2}:
        raise ValueError("Missing XInput 1.3 ordinal evidence")
    result["xinput1_3.dll", 2] = result["xinput9_1_0.dll", "XInputGetState"]
    return result


def trampolines(text, slot, fixups):
    """A six-byte indirect jump may also occur in a tail-calling function."""
    code = b"\xff\x25" + pack("<I", slot)
    start = 0
    while (i := text.raw.find(code, start)) >= 0:
        start = i + 1
        address = text.start + i
        if fixups(address, len(code), [2]):
            yield address


def resolve(imports, text, fixups, symbols):
    bound = {}
    rows = []
    for dll, lookup, slot in imports:
        choices = symbols.get((dll.lower(), lookup), set())
        if len(choices) != 1:
            raise ValueError(f"Missing or conflicting SDK aliases for {dll} {lookup}")
        (symbol,) = choices
        indirect = "__imp_" + symbol
        jumps = tuple(trampolines(text, slot, fixups))
        if not jumps or indirect in bound:
            raise ValueError(f"Missing jump or duplicate slot for {symbol}")
        bound[indirect] = slot
        if len(jumps) == 1:
            bound[symbol] = jumps[0]
        rows.append((dll, lookup, symbol, slot, jumps))
    return bound, rows


class Imports:
    def __init__(self, directory, archive_members, writer):
        self.symbols = sdk_symbols(directory, archive_members)
        self.writer = writer

    def verify(self, build, module, data, located, text, fixups, metadata):
        bound, rows = resolve(Image(data).imports(), text, fixups, self.symbols)
        sites = defaultdict(set)
        for f, start in located:
            for ref in f.refs:
                name = ref.symbol.name
                if ref.symbol.storage != 2 or name not in bound:
                    continue
                if ref.target(f.code, start, text.raw, text.start) != bound[name]:
                    raise ValueError(f"Conflicting import reference to {name}")
                sites[name].add(start + ref.offset)
        for name, a in bound.items():
            metadata.bind(name, a)
        for dll, lookup, symbol, slot, jumps in rows:
            self.writer.writerow(
                [
                    build,
                    module,
                    dll,
                    f"#{lookup}" if isinstance(lookup, int) else lookup,
                    symbol,
                    f"0x{slot:08x}",
                    " ".join(f"0x{a:08x}" for a in jumps),
                    len(sites["__imp_" + symbol]),
                    len(sites[symbol]),
                ]
            )


def main():
    p = argparse.ArgumentParser(description="Recheck the pinned XInput 1.3 exports")
    p.add_argument(
        "files", type=Path, nargs="+", help="private x86 XInput1_3.dll copies"
    )
    for path in p.parse_args().files:
        data = path.read_bytes()
        digest = sha256(data).hexdigest()
        actual = {n: e.ordinal for n, e in Image(data).exports().items()}
        if PINS["xinput1_3.dll"].get(digest) != actual:
            raise ValueError(f"Unknown XInput image or changed names at {digest}")
        print(
            f"PASS {digest}: {len(actual)} names, XInputGetState ordinal {actual['XInputGetState']}"
        )


if __name__ == "__main__":
    main()
