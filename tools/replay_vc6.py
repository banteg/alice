"""Check the 2000 runtime labels against isolated original x86 behavior."""

import argparse
import csv
from collections import defaultdict
from pathlib import Path
from struct import pack, unpack

from link_audit import image_parts
from probe_pmove import ROOT, u32
from replay_strings import IMAGES, LEFT, RIGHT, STOP, VALUES
from survey import load, matcher
from unicorn import UC_ARCH_X86, UC_MODE_32, Uc
from unicorn.x86_const import (
    UC_X86_REG_EAX as EAX,
)
from unicorn.x86_const import (
    UC_X86_REG_EIP as EIP,
)
from unicorn.x86_const import (
    UC_X86_REG_ESP as ESP,
)
from vc6_runtime import DELEGATES, DELETE, NEW, crosscheck, shapes

STACK = 0x28000


def words(*values):
    return b"".join(pack("<I", v & 0xFFFFFFFF) for v in values)


def floating_point(text, output):
    """Find the startup routine that installs all six formatting pointers."""
    pos = output - text.start + 0x3AA
    if text.raw[pos : pos + 2] != b"\xff\x15":
        raise ValueError("Missing indirect floating-point call")
    table = u32(text.raw, pos + 2)
    marker = b"\xa3" + words(table)
    if text.raw.count(marker) != 1:
        raise ValueError("Ambiguous formatting table")
    start = text.raw.index(marker) - 15
    raw = text.raw[start : start + 56]
    stores = [(5, 1), (20, 2), (30, 3), (40, 4)]
    if (
        len(raw) != 56
        or raw[0] != 0xB8
        or raw[50:] != b"\xa3" + words(table + 20) + b"\xc3"
        or any(raw[i : i + 6] != b"\xc7\x05" + words(table + 4 * j) for i, j in stores)
    ):
        raise ValueError("Unexpected floating-point initializer")
    first = u32(raw, 1)
    functions = [first, *(u32(raw, i + 6) for i, _ in stores), first]
    if any(not 0 <= a - text.start < len(text.raw) for a in functions):
        raise ValueError("Formatting pointer outside the original code")
    return text.start + start, table, words(*functions)


class Replay:
    def __init__(self, data, entries):
        self.cpu = cpu = Uc(UC_ARCH_X86, UC_MODE_32)
        parts = image_parts(data)
        for start, raw, length in parts.values():
            cpu.mem_map(start, (length + 4095) & ~4095)
            cpu.mem_write(start, raw)
        cpu.mem_map(STOP, 0x20000)
        text = parts[b".text"]
        _, _, fixups = matcher(data, text)
        self.entries = entries
        self.total = 0
        found = {}
        for name, shape in shapes().items():
            address = entries[name]
            fields = shape.check(
                text, address, fixups, entries.get(DELEGATES.get(name))
            )
            found[name] = address, None, None, *fields
        crosscheck(found)
        self.targets = {name: row[3] for name, row in found.items()}
        init, table, expected = floating_point(text, self.targets["_sprintf"][0])
        self.call(init)
        if cpu.mem_read(table, len(expected)) != expected:
            raise ValueError("Floating-point setup did not populate the table")

    def call(self, entry, *args, helpers=(), size=None):
        cpu = self.cpu
        start = self.entries[entry] if isinstance(entry, str) else entry
        cpu.mem_write(STACK, words(STOP, *args))
        cpu.reg_write(ESP, STACK)
        if size is not None:
            cpu.reg_write(EAX, size)
        # Stop at the lower-level heap and lock routines. Verify the order
        # and their actual arguments, then supply only the declared results.
        for callee, arguments, result in helpers:
            cpu.emu_start(start, callee, count=1000)
            sp = cpu.reg_read(ESP)
            if cpu.reg_read(EIP) != callee or cpu.mem_read(
                sp + 4, 4 * len(arguments)
            ) != words(*arguments):
                raise ValueError(f"Unexpected helper call from {entry}")
            start = u32(cpu.mem_read(sp, 4), 0)
            cpu.reg_write(ESP, sp + 4)
            cpu.reg_write(EAX, result)
        cpu.emu_start(start, STOP, count=50000)
        if cpu.reg_read(EIP) != STOP or cpu.reg_read(ESP) != STACK + 4 - (size or 0):
            raise ValueError(f"Unexpected return from {entry}")
        self.total += 1
        return cpu.reg_read(EAX)

    def memory(self):
        alloc, retry = self.targets["__nh_malloc"]
        lock, find, release, unlock, _ = self.targets["_free"]
        for size in (0, 1, 16, 4095, 4096, 4097, 12345):
            self.call("__chkstk", size=size)
            if self.call(NEW, size, helpers=[(alloc, [size], RIGHT)]) != RIGHT:
                raise ValueError("operator new lost the allocation result")
            if self.call(NEW, size, helpers=[(alloc, [size], 0), (retry, [size], 0)]):
                raise ValueError("operator new did not propagate failure")
        if self.call(NEW, 0xFFFFFFFF):
            raise ValueError("Oversized allocation succeeded")
        self.call(DELETE, 0)
        self.call(
            DELETE,
            RIGHT,
            helpers=[
                (lock, [9], 0),
                (find, [RIGHT], LEFT),
                (release, [LEFT, RIGHT], 0),
                (unlock, [9], 0),
            ],
        )

    def characters(self):
        for value in range(-1, 256):
            for name, expected in (
                ("_isdigit", 4 if 48 <= value <= 57 else 0),
                ("_tolower", value + 32 if 65 <= value <= 90 else value),
                ("_toupper", value - 32 if 97 <= value <= 122 else value),
            ):
                if self.call(name, value) != expected & 0xFFFFFFFF:
                    raise ValueError(f"Unexpected {name}({value}) result")

    def copies(self):
        for source in range(4):
            for target in range(4):
                for raw in (
                    b"",
                    b"A",
                    b"ab\0tail",
                    b"\xff\x80X",
                    b"alice.pk3",
                    bytes(range(1, 68)),
                ):
                    self.cpu.mem_write(LEFT + source, raw + bytes(4))
                    for n in (*range(18), 31, 64, 70):
                        before = b"?" * 80
                        self.cpu.mem_write(RIGHT - 1, before)
                        dest = RIGHT + target
                        result = self.call("_strncpy", dest, LEFT + source, n)
                        expected = raw.split(b"\0")[0][:n].ljust(n, b"\0")
                        i = target + 1
                        if result != dest or self.cpu.mem_read(RIGHT - 1, 80) != (
                            before[:i] + expected + before[i + n :]
                        ):
                            raise ValueError(
                                f"strncpy failed at {source}, {target}, {raw!r}, {n}"
                            )

    def formats(self):
        self.cpu.mem_write(VALUES + 512, b"Alice\0")
        for fmt, args, expected in (
            (b"", (), b""),
            (b"%% %d %u", (-2147483648, -1), b"% -2147483648 4294967295"),
            (b"%s %c %08X", (VALUES + 512, 33, 254), b"Alice ! 000000FE"),
            (b"%.*s %i", (3, VALUES + 512, 2000), b"Ali 2000"),
            (b"%.3f", unpack("<II", pack("<d", 1.5)), b"1.500"),
            (b"%f", unpack("<II", pack("<d", -21.125)), b"-21.125000"),
        ):
            self.cpu.mem_write(LEFT, fmt + b"\0")
            self.cpu.mem_write(VALUES, words(*args, 0))
            for name, values in (("_sprintf", args), ("_vsprintf", (VALUES,))):
                self.cpu.mem_write(RIGHT - 1, b"?" * 64)
                n = self.call(name, RIGHT, LEFT, *values)
                if n != len(expected) or self.cpu.mem_read(RIGHT - 1, n + 3) != (
                    b"?" + expected + b"\0?"
                ):
                    raise ValueError(f"{name} disagrees for {fmt!r}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--refs", type=Path, default=ROOT / ".local/refs")
    p.add_argument("--table", type=Path, default=ROOT / "analysis/vc6-runtime.tsv")
    args = p.parse_args()
    groups = defaultdict(dict)
    with args.table.open() as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            group = groups[row["build"], row["module"]]
            if row["symbol"] in group:
                raise ValueError("Duplicate VC6 routine")
            group[row["symbol"]] = int(row["address"], 16)
    if groups.keys() != IMAGES.keys():
        raise ValueError("Expected the 2000 demo and four DLLs")
    for key, path in IMAGES.items():
        build, module = key
        entries = groups[key]
        if entries.keys() != shapes().keys() or len(set(entries.values())) != len(
            entries
        ):
            raise ValueError(f"Missing or aliased VC6 routines in {key}")
        replay = Replay(load(args.refs / build, build, path), entries)
        replay.memory()
        replay.characters()
        replay.copies()
        replay.formats()
        print(f"PASS {build}/{module}: {len(entries)} entries, {replay.total} calls")


if __name__ == "__main__":
    main()
