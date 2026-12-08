"""Replay Pmove in the Intel and PowerPC modules of the original Mac updater."""

import argparse
import csv
import io
import math
import struct
from collections import Counter
from pathlib import Path

from mac_runtime import Module
from mac_symbols import DMG, images
from probe_pmove import ROOT
from replay_movement import (
    BASE,
    MOVE,
    RETURN,
    STACK,
    World,
    compare_world,
    native_results,
)
from unicorn import UC_HOOK_CODE
from unicorn.ppc_const import UC_PPC_REG_FPR1
from unicorn.x86_const import UC_X86_REG_ESP

TRIG = {"_sin": math.sin, "_cos": math.cos, "_sqrt": math.sqrt}
RESULT, LOAD = BASE + 0x3040, BASE + 0x3050


def single(value):
    return struct.unpack(">f", struct.pack(">f", value))[0]


class MacWorld(World):
    """Map sections at original addresses. No bundle entry point or constructors."""

    def __init__(self, image):
        self.module = module = Module(image, BASE)
        self.endian, self.pc = module.order, module.pc
        self.result, self.ret = module.result, module.ret
        super().__init__(module.cpu, movement_symbols(image))
        if not module.powerpc:
            # Load the host math result into ST(0) and return to the caller.
            self.cpu.mem_write(LOAD, b"\xdd\x05" + struct.pack("<I", RESULT) + self.ret)
        self.used = Counter()
        self.visits = Counter()
        self.cases = {}
        for name, address in self.movement.items():
            self.cpu.hook_add(UC_HOOK_CODE, self.enter, name, address, address)
        self.cpu.hook_add(
            UC_HOOK_CODE, self.dispatch, begin=min(module.stubs), end=max(module.stubs)
        )

    def prepare(self):
        self.module.prepare(STACK, RETURN, MOVE)

    def arguments(self, count):
        return self.module.arguments(count)

    def enter(self, cpu, address, size, name):
        self.visits[name] += 1

    def replay(self):
        for name, values in super().replay():
            direct = {
                "ground": "_Pmove_GroundTrace",
                "legacy-step": "_PM_StepMove",
                "legacy-slide": "_PM_FakkSlideMove",
            }
            if self.visits["_Pmove"] != int(name != "ground") or (
                name in direct and self.visits[direct[name]] != 1
            ):
                raise ValueError(f"Unexpected movement dispatch for {name}")
            self.cases[name] = self.visits.copy()
            self.visits.clear()
            yield name, values

    def dispatch(self, cpu, address, size, _):
        sym = self.module.stubs[address]
        if sym.address:
            cpu.reg_write(self.pc, sym.address)
            return
        name = sym.name
        self.used[name] += 1
        if name in ("_memset", "_memcpy"):
            dest, value, count = self.arguments(3)
            if count > 0x10000:
                raise ValueError(f"Unexpected {name} size {count}")
            raw = (
                bytes([value & 255]) * count
                if name == "_memset"
                else bytes(cpu.mem_read(value, count))
            )
            cpu.mem_write(dest, raw)
            self.integer_result(dest)
        elif name.removesuffix("f") in TRIG:
            narrow = name.endswith("f")
            value = self.argument_fp(narrow)
            function = TRIG[name.removesuffix("f")]
            result = function(single(value) if narrow else value)
            self.result_fp(single(result) if narrow else result)
        else:
            raise ValueError(f"Unexpected Mac movement dependency: {name}")

    def argument_fp(self, narrow):
        if self.module.powerpc:
            bits = self.cpu.reg_read(UC_PPC_REG_FPR1)
            return struct.unpack(">d", struct.pack(">Q", bits))[0]
        return self.read(self.cpu.reg_read(UC_X86_REG_ESP) + 4, "f" if narrow else "d")[
            0
        ]

    def result_fp(self, value):
        if self.module.powerpc:
            bits = struct.unpack(">Q", struct.pack(">d", value))[0]
            self.cpu.reg_write(UC_PPC_REG_FPR1, bits)
        else:
            self.write(RESULT, "d", value)
            self.cpu.reg_write(self.pc, LOAD)


def movement_symbols(image):
    with (ROOT / "analysis/pmove.tsv").open() as stream:
        expected = {r["symbol"] for r in csv.DictReader(stream, delimiter="\t")}
    found = [(s.name, s.address) for s in image.code() if s.name in expected]
    if (
        len(found) != 31
        or len({a for _, a in found}) != 31
        or {name for name, _ in found} != expected
    ):
        raise ValueError("Expected all 31 distinct original movement functions")
    return dict(found)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dmg", type=Path, default=DMG)
    p.add_argument("--native", type=Path, default=ROOT / "build/native")
    p.add_argument(
        "--out", type=Path, help="write a new entry-count table instead of comparing"
    )
    args = p.parse_args()
    fields, expected = native_results(args.native, "2000")
    rows = []
    labels = [row[0] for row in expected]
    for module, arch, image in images(args.dmg):
        if module == "engine":
            continue
        world = MacWorld(image)
        compare_world(f"Mac 1.1.2 {arch} {module}", world, fields, expected)
        for symbol, addr in world.movement.items():
            rows.append(
                (
                    module,
                    arch,
                    symbol,
                    f"0x{addr:08x}",
                    *(world.cases[case][symbol] for case in labels),
                )
            )
    if len(rows) != 31 * 8:
        raise ValueError("Expected eight original Mac modules")
    buf = io.StringIO()
    table = csv.writer(buf, delimiter="\t", lineterminator="\n")
    table.writerow(("module", "arch", "symbol", "address", *labels))
    table.writerows(sorted(rows))
    if args.out:
        with args.out.open("x") as out:
            out.write(buf.getvalue())
    elif buf.getvalue() != (ROOT / "analysis/mac-movement.tsv").read_text():
        raise ValueError("Mac movement entry counts changed")


if __name__ == "__main__":
    main()
