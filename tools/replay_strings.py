"""Exercise each original 2000 case-insensitive comparator in its C locale."""

import argparse
import csv
from collections import defaultdict
from ctypes import c_int32
from pathlib import Path
from struct import pack

from link_audit import image_parts
from probe_pmove import ROOT
from survey import load
from unicorn import UC_ARCH_X86, UC_MODE_32, Uc
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

STOP, VALUES, LEFT, RIGHT, STACK = 0x10000, 0x11000, 0x12000, 0x13000, 0x14F00
IMAGES = {
    ("demo-2000", "alice"): "alice.exe",
    ("demo-2000", "fgamex86"): "demo/fgamex86.dll",
    ("demo-2000", "cgamex86"): "demo/cgamex86.dll",
    ("disc-2000", "fgamex86"): "base/fgamex86.dll",
    ("disc-2000", "cgamex86"): "base/cgamex86.dll",
}
LIMITED = {"__strnicmp", "_Q_stricmpn"}


def targets(path):
    groups = defaultdict(dict)
    with path.open() as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            group = groups[row["build"], row["module"]]
            symbol = row["symbol"]
            if symbol in group or int(row["references"]) <= 0:
                raise ValueError(f"Ambiguous or unused target {row}")
            group[symbol] = int(row["address"], 16)
    if groups.keys() != IMAGES.keys():
        raise ValueError("Expected the demo executable and four game and client DLLs")
    for key, group in groups.items():
        expected = {"__stricmp", "_Q_stricmp", "_Q_stricmpn"}
        if key[1] != "cgamex86":
            expected.add("__strnicmp")
        if set(group) != expected or len(set(group.values())) != len(group):
            raise ValueError(f"Missing or aliased comparators in {key}: {group}")
    return groups


def ranks(symbol):
    # VC6 compares unsigned bytes after ASCII lowercasing. The game's
    # Q_stricmpn compares signed char after ASCII uppercasing.
    if symbol.startswith("__"):
        return bytes(range(256)).lower()
    return tuple(i if i < 128 else i - 256 for i in bytes(range(256)).upper())


def compare(data, group):
    cpu = Uc(UC_ARCH_X86, UC_MODE_32)
    parts = image_parts(data)
    for start, raw, length in parts.values():
        cpu.mem_map(start, (length + 4095) & ~4095)
        cpu.mem_write(start, raw)
    cpu.mem_map(STOP, 0x5000)
    cpu.mem_write(VALUES, b"".join(pack("<I", i) for i in range(256)))

    def call(entry, a, b, limit):
        cpu.mem_write(STACK, pack("<IIII", STOP, a, b, limit))
        cpu.reg_write(UC_X86_REG_ESP, STACK)
        cpu.emu_start(entry, STOP, count=2000)
        if cpu.reg_read(UC_X86_REG_EIP) != STOP:
            raise ValueError(f"Comparison at {entry:#x} did not return")
        return c_int32(cpu.reg_read(UC_X86_REG_EAX)).value

    for symbol, entry in group.items():
        text = parts[b".text"]
        if not 0 <= entry - text.start < len(text.raw):
            raise ValueError(f"{symbol} outside code at {entry:#x}")
        order = ranks(symbol)
        for a, x in enumerate(order):
            for b, y in enumerate(order):
                actual = call(entry, VALUES + 4 * a, VALUES + 4 * b, 1)
                expected = (x > y) - (x < y)
                if actual != expected:
                    raise ValueError(f"{symbol}({a}, {b}): {actual} != {expected}")
        extra = 0
        for left, right in (
            (b"", b"x"),
            (b"Menu", b"mENU"),
            (b"Alice", b"AlicE1"),
            (b"XyZ_", b"xyza"),
            (b"ab\x00c", b"AB\x00d"),
            (b"ab\x80", b"aB\xff"),
            (b"ModEls/", b"models\\"),
        ):
            cpu.mem_write(LEFT, left + b"\0")
            cpu.mem_write(RIGHT, right + b"\0")
            for n in range(max(len(left), len(right)) + 2):
                limit = n if symbol in LIMITED else None
                # Retain the terminator when ordering negative signed bytes.
                x, y = (
                    [order[c] for c in (s.split(b"\0")[0] + b"\0")[:limit]]
                    for s in (left, right)
                )
                expected = (x > y) - (x < y)
                actual = call(entry, LEFT, RIGHT, n)
                if actual != expected:
                    raise ValueError(
                        f"{symbol}({left!r}, {right!r}, {n}): {actual} != {expected}"
                    )
                extra += 1
        print(
            f"  {symbol} at {entry:#010x}: 65536 pairs and {extra} prefix tests",
            flush=True,
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--refs", type=Path, default=ROOT / ".local/refs")
    p.add_argument("--table", type=Path, default=ROOT / "analysis/string-calls.tsv")
    args = p.parse_args()
    for key, group in targets(args.table).items():
        build, module = key
        compare(load(args.refs / build, build, IMAGES[key]), group)
        print(f"PASS {build}/{module}", flush=True)


if __name__ == "__main__":
    main()
