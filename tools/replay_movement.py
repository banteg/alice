"""Shared movement fixtures and the six original Windows DLL comparisons."""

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
# The 32-bit field offsets come from tools/movement_layout.c. Keep native
# pointers out of this layout. The fixture lives outside every reference image.
BASE = 0x3000000
PS, MOVE = BASE + 0x1000, BASE + 0x2000
TRACE, CONTENTS, RETURN = BASE + 0x3000, BASE + 0x3010, BASE + 0x3020
STACK = BASE + 0x1FF00


def entries(table, dll):
    with (ROOT / "analysis" / table).open() as f:
        found = [
            (r["symbol"], int(r["va"], 16))
            for r in csv.DictReader(f, delimiter="\t")
            if r["image"] == dll
        ]
    if len(found) != 31 or len(dict(found)) != 31 or len({a for _, a in found}) != 31:
        raise ValueError(f"Expected 31 distinct movement functions in {dll}")
    return dict(found)


def intersect(start, end, planes):
    """Clip against horizontal and vertical half-spaces expanded by the player bounds."""
    enter, leave, contact = 0, 1, None
    for axis, normal, bound in planes:
        a, b = ((point[axis] - bound) * normal for point in (start, end))
        if min(a, b) >= 0:
            return None
        if a >= 0 and (fraction := a / (a - b)) >= enter:
            enter, contact = fraction, (axis, normal, bound)
        if b >= 0:
            leave = min(leave, a / (a - b))
    if enter >= leave:
        return None
    inside = contact is None
    axis, normal, bound = contact or planes[0]
    pos = [x + enter * (y - x) for x, y in zip(start, end)]
    if not inside:
        pos[axis] = bound
    stays = inside and all((end[i] - v) * n < 0 for i, n, v in planes)
    return enter, inside, stays, axis, normal, pos


class World:
    """The fixture is shared. Each ABI supplies the call and return convention."""

    endian = "<"
    pc = UC_X86_REG_EIP
    result = UC_X86_REG_EAX
    stack = STACK
    ret = b"\xc3"

    def __init__(self, cpu, movement):
        self.movement, self.cpu = movement, cpu
        cpu.mem_map(BASE, 0x20000)
        for at, callback in [(TRACE, self.trace), (CONTENTS, self.contents)]:
            cpu.mem_write(at, self.ret)
            cpu.hook_add(UC_HOOK_CODE, callback, begin=at, end=at)

    def arguments(self, count):
        return self.read(self.cpu.reg_read(UC_X86_REG_ESP) + 4, f"{count}I")

    def integer_result(self, value):
        self.cpu.reg_write(self.result, value)

    def prepare(self):
        self.write(self.stack, "II", RETURN, MOVE)
        self.cpu.reg_write(UC_X86_REG_ESP, self.stack)

    def read(self, addr, fmt):
        return struct.unpack(
            self.endian + fmt,
            self.cpu.mem_read(addr, struct.calcsize(self.endian + fmt)),
        )

    def write(self, addr, fmt, *args):
        self.cpu.mem_write(addr, struct.pack(self.endian + fmt, *args))

    def trace(self, cpu, *args):
        self.traces += 1
        self.order = ((self.order ^ 2) * 16777619) & 0xFFFFFFFF
        out, start, mins, maxs, end, _, mask, _ = self.arguments(8)
        s, e = self.read(start, "3f"), self.read(end, "3f")
        left, _, low = self.read(mins, "3f") if mins else (0, 0, 0)
        right = self.read(maxs, "f")[0] if maxs else 0
        floor = [(2, 1, -low)]
        if self.terrain == "ledge":
            floor.append((0, 1, -left))
        shapes = [(floor, 7 if self.terrain == "platform" else 1022)]
        if self.terrain in {"curb", "bank"}:
            edge, height = (24, 16) if self.terrain == "curb" else (80, 128)
            shapes.append(([(2, 1, height - low), (0, -1, edge - right)], 1022))
        cpu.mem_write(out, bytes(60))
        first = 1
        self.write(out + 8, "4f", first, *e)
        self.write(out + 52, "i", 1023)
        for planes, entity in shapes:
            hit = intersect(s, e, planes) if mask & 1 else None
            if hit and hit[0] < first:
                first, inside, stays, axis, normal, pos = hit
                self.write(out, "ii4f", stays, inside, first, *pos)
                direction = [0, 0, 0]
                direction[axis] = normal
                self.write(out + 24, "3f", *direction)
                self.write(out + 40, "B", 3 if normal < 0 else axis)
                self.write(out + 48, "ii", 1, entity)

    def contents(self, cpu, *args):
        self.queries += 1
        self.order = ((self.order ^ 1) * 16777619) & 0xFFFFFFFF
        (point,) = self.arguments(1)
        x, _, z = self.read(point, "3f")
        contents = 0
        if self.terrain in {"pool", "bank"} and z < 128:
            contents = 1 if self.terrain == "bank" and x >= 80 else 32
        self.integer_result(contents)

    def reset(self, z=0, mode=0, terrain="floor"):
        self.traces = self.queries = self.clipped = 0
        self.order = 2166136261
        self.terrain = terrain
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
        return self.call("_Pmove")

    def call(self, name):
        self.prepare()
        try:
            self.cpu.emu_start(self.movement[name], RETURN, count=2000000)
        except UcError as e:
            raise RuntimeError(f"{e} at {self.cpu.reg_read(self.pc):#x}") from e
        if self.cpu.reg_read(self.pc) != RETURN:
            raise RuntimeError(f"{name} exceeded its instruction budget")
        if name == "_PM_FakkSlideMove":
            self.clipped = self.cpu.reg_read(self.result)
        return (
            *self.read(PS, "i"),
            *self.read(PS + 24, "6f"),
            *self.read(MOVE + 208, "i"),
            self.traces,
            self.queries,
            self.order,
            *self.read(PS + 72, "i"),
            *self.read(PS + 68, "i"),
            *self.read(PS + 12, "ii"),
            *self.read(PS + 76, "ii3f"),
            *self.read(MOVE + 36, "i"),
            *self.read(MOVE + 168, "ii"),
            *self.read(MOVE + 18, "b"),
            self.clipped,
        )

    def replay(self):
        self.reset(mode=1)
        yield "noclip", self.tick(100, 127)
        self.reset(mode=1)
        yield "half", self.tick(50, 127)
        yield "split", self.tick(100, 127)
        yield "stale", self.tick(90, 0)
        self.reset()
        yield "walk", self.tick(200, 127)
        self.reset(z=96)
        yield "fall", self.tick(100, 0)
        yield "land", self.tick(750, 0)
        self.reset(z=32, terrain="pool")
        yield "swim", self.tick(150, 91, 37)
        self.reset(z=76, terrain="bank")
        yield "waterjump", self.tick(50, 127)
        yield "apex", self.tick(450, 127)
        self.reset(mode=2)
        self.write(PS + 176, "i", 0)
        self.write(PS + 36, "f", 180)
        yield "dead", self.tick(50, 127)
        self.reset(z=-3, terrain="platform")
        yield "unstick", self.tick(10, 0)
        self.reset(terrain="ledge")
        self.write(PS + 24, "f", 14)
        yield "ledge", self.tick(50, 0)
        self.reset(terrain="curb")
        yield "curb", self.tick(100, 127)
        self.reset()
        yield "ground", self.call("_Pmove_GroundTrace")
        # Prime the module's pm and pml via a real command before exercising
        # each alternative function outside the normal Pmove call graph.
        for label, symbol in (
            ("legacy-step", "_PM_StepMove"),
            ("legacy-slide", "_PM_FakkSlideMove"),
        ):
            self.reset(terrain="curb")
            self.tick(50, 0)
            self.write(PS + 36, "3f", 320, 80, 0)
            yield label, self.call(symbol)


def windows(data, movement):
    cpu = Uc(UC_ARCH_X86, UC_MODE_32)
    pe = u32(data, 60)
    opt = pe + 24
    base = u32(data, opt + 28)
    count, size = struct.unpack_from("<H12xH", data, pe + 6)
    cpu.mem_map(base, (u32(data, opt + 56) + 4095) & ~4095)
    for _, rva, blob, _, _ in sections(data, opt + size, count):
        if blob:
            cpu.mem_write(base + rva, blob)
    cpu.reg_write(UC_X86_REG_FPCW, 0x027F)
    return World(cpu, movement)


def native_results(native, edition):
    report = subprocess.check_output([native / f"alice-move-{edition}"], text=True)
    rows = csv.reader(io.StringIO(report), delimiter="\t")
    _, *fields = next(rows)
    return fields, list(rows)


def compare_world(label, world, fields, expected):
    peak = 0
    for (case, values), (name, *native_values) in zip(
        world.replay(), expected, strict=True
    ):
        if case != name:
            raise ValueError(f"expected {case}, got {name}")
        for field, a, b in zip(fields, values, native_values, strict=True):
            b = float(b)
            tolerance = (
                0.0001
                if field in {"x", "y", "z", "vx", "vy", "vz", "dx", "dy", "dz"}
                else 0
            )
            if tolerance:
                b = struct.unpack("<f", struct.pack("<f", b))[0]
            error = abs(a - b)
            if not math.isfinite(error) or error > tolerance:
                raise ValueError(f"{label} {case} {field}: original {a}, native {b}")
            peak = max(peak, error)
    print(f"{label}: {len(expected)} cases, max absolute delta {peak:.8g}")
    return peak


def compare(build, refs, native):
    prefix, table, edition = PROFILES[build]
    fields, expected = native_results(native, edition)
    for dll in ["fgamex86.dll", "cgamex86.dll"]:
        path = prefix + "/" + dll
        data = verify(
            (refs / build / path).read_bytes(),
            PINS[build]["images"][path]["sha256"],
            path,
        )
        world = windows(data, entries(table, dll))
        compare_world(f"{build} {dll}", world, fields, expected)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--refs", type=Path, default=ROOT / ".local/refs")
    p.add_argument("--native", type=Path, default=ROOT / "build/native")
    p.add_argument("--build", action="append", choices=PROFILES)
    args = p.parse_args()
    for profile in args.build or PROFILES:
        compare(profile, args.refs, args.native)
