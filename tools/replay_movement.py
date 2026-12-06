"""Compare the native synthetic world with Pmove in the pinned Windows DLLs."""

import argparse
import csv
import io
import json
import math
import struct
import subprocess
from pathlib import Path

from probe_pmove import ROOT, sections, u32, verify
from unicorn import UC_ARCH_X86, UC_HOOK_CODE, UC_MODE_32, Uc, UcError
from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_EIP,
    UC_X86_REG_ESP,
    UC_X86_REG_FPCW,
)

PINS = json.loads((ROOT / "decomp/builds.json").read_text())
PROFILES = {
    "demo-2000": ("demo", "pmove.tsv", "2000"),
    "disc-2000": ("base", "pmove-disc.tsv", "2000"),
    "win-2011": ("bin", "pmove-2011.tsv", "2011"),
}
# Win32 field offsets come from tools/movement_layout.c. Keep native pointers out
# of this layout. These low pages are private to the emulator.
PS, MOVE, TRACE, CONTENTS, RETURN, STACK = (
    0x11000,
    0x12000,
    0x13000,
    0x13010,
    0x13020,
    0x2FF00,
)


def entry(table, dll):
    with (ROOT / "analysis" / table).open() as f:
        [address] = [
            int(r["va"], 16)
            for r in csv.DictReader(f, delimiter="\t")
            if r["image"] == dll and r["symbol"] == "_Pmove"
        ]
        return address


class World:
    def __init__(self, data, address):
        self.address = address
        self.cpu = cpu = Uc(UC_ARCH_X86, UC_MODE_32)
        pe = u32(data, 60)
        opt = pe + 24
        base = u32(data, opt + 28)
        count, size = struct.unpack_from("<H12xH", data, pe + 6)
        cpu.mem_map(base, (u32(data, opt + 56) + 4095) & ~4095)
        for _, rva, blob, _, _ in sections(data, opt + size, count):
            if blob:
                cpu.mem_write(base + rva, blob)
        cpu.mem_map(0x10000, 0x20000)
        # Only the two world queries cross into Python. No loader, DllMain,
        # OS services or host-native execution of game code.
        for at, callback in [(TRACE, self.trace), (CONTENTS, self.contents)]:
            cpu.mem_write(at, b"\xc3")
            cpu.hook_add(UC_HOOK_CODE, callback, begin=at, end=at)
        cpu.reg_write(UC_X86_REG_FPCW, 0x027F)

    def read(self, addr, fmt):
        return struct.unpack(
            "<" + fmt, self.cpu.mem_read(addr, struct.calcsize("<" + fmt))
        )

    def write(self, addr, fmt, *args):
        self.cpu.mem_write(addr, struct.pack("<" + fmt, *args))

    def trace(self, cpu, *args):
        self.traces += 1
        self.order = ((self.order ^ 2) * 16777619) & 0xFFFFFFFF
        out, start, mins, _, end, _, mask, _ = self.read(
            cpu.reg_read(UC_X86_REG_ESP) + 4, "8I"
        )
        s, e = self.read(start, "3f"), self.read(end, "3f")
        low = self.read(mins + 8, "f")[0] if mins else 0
        a, b = s[2] + low, e[2] + low
        hit = bool(mask & 1 and (a < 0 or b < 0))
        frac = (0 if a < 0 else a / (a - b)) if hit else 1
        pos = [x + frac * (y - x) for x, y in zip(s, e)]
        cpu.mem_write(out, bytes(60))
        if hit:
            if a >= 0:
                pos[2] = -low
            self.write(out, "ii", a < 0, a < 0 and b < 0)
            self.write(out + 32, "f", 1)
            self.write(out + 40, "B", 2)
        self.write(out + 8, "4f", frac, *pos)
        self.write(out + 48, "ii", int(hit), 1022 if hit else 1023)

    def contents(self, cpu, *args):
        self.queries += 1
        self.order = ((self.order ^ 1) * 16777619) & 0xFFFFFFFF
        (point,) = self.read(cpu.reg_read(UC_X86_REG_ESP) + 4, "I")
        cpu.reg_write(
            UC_X86_REG_EAX,
            32 if self.water and self.read(point + 8, "f")[0] < 128 else 0,
        )

    def reset(self, z=0, mode=0, water=False):
        self.traces = self.queries = 0
        self.order = 2166136261
        self.water = water
        self.cpu.mem_write(PS, bytes(1048))
        self.cpu.mem_write(MOVE, bytes(224))
        self.write(PS + 4, "i", mode)
        self.write(PS + 32, "f", z)
        self.write(PS + 48, "ii", 800, 320)
        self.write(PS + 68, "i", 1023)
        self.write(PS + 172, "ii", 58, 100)
        self.write(MOVE, "I", PS)
        self.write(MOVE + 24, "I", 33619969)
        self.write(MOVE + 212, "II", TRACE, CONTENTS)

    def tick(self, t, forward, right=0):
        self.write(MOVE + 4, "i", t)
        self.write(MOVE + 18, "bb", forward, right)
        self.write(STACK, "II", RETURN, MOVE)
        self.cpu.reg_write(UC_X86_REG_ESP, STACK)
        try:
            self.cpu.emu_start(self.address, RETURN, count=2000000)
        except UcError as e:
            raise RuntimeError(f"{e} at {self.cpu.reg_read(UC_X86_REG_EIP):#x}") from e
        if self.cpu.reg_read(UC_X86_REG_EIP) != RETURN:
            raise RuntimeError("Pmove exceeded its instruction budget")
        return (
            *self.read(PS, "i"),
            *self.read(PS + 24, "6f"),
            *self.read(MOVE + 208, "i"),
            self.traces,
            self.queries,
            self.order,
            *self.read(PS + 72, "i"),
            *self.read(PS + 68, "i"),
        )

    def replay(self):
        self.reset(mode=1)
        yield "noclip", self.tick(100, 127)
        self.reset()
        yield "walk", self.tick(200, 127)
        self.reset(z=96)
        yield "fall", self.tick(100, 0)
        yield "land", self.tick(750, 0)
        self.reset(z=32, water=True)
        yield "swim", self.tick(150, 91, 37)


def compare(build, refs, native):
    prefix, table, edition = PROFILES[build]
    report = subprocess.check_output([native / f"alice-move-{edition}"], text=True)
    rows = csv.reader(io.StringIO(report), delimiter="\t")
    _, *fields = next(rows)
    expected = list(rows)
    for dll in ["fgamex86.dll", "cgamex86.dll"]:
        path = prefix + "/" + dll
        data = verify(
            (refs / build / path).read_bytes(),
            PINS[build]["images"][path]["sha256"],
            path,
        )
        world = World(data, entry(table, dll))
        peak = 0
        for (case, values), (label, *native_values) in zip(
            world.replay(), expected, strict=True
        ):
            if case != label:
                raise ValueError(f"expected {case}, got {label}")
            for field, a, b in zip(fields, values, native_values, strict=True):
                b = float(b)
                tolerance = 0.0001 if field in {"x", "y", "z", "vx", "vy", "vz"} else 0
                if tolerance:
                    b = struct.unpack("<f", struct.pack("<f", b))[0]
                error = abs(a - b)
                if not math.isfinite(error) or error > tolerance:
                    raise ValueError(
                        f"{build} {dll} {case} {field}: original {a}, native {b}"
                    )
                peak = max(peak, error)
        print(f"{build} {dll}: {len(expected)} cases, max absolute delta {peak:.8g}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--refs", type=Path, default=ROOT / ".local/refs")
    p.add_argument("--native", type=Path, default=ROOT / "build/native")
    p.add_argument("--build", action="append", choices=PROFILES)
    args = p.parse_args()
    for profile in args.build or PROFILES:
        compare(profile, args.refs, args.native)
