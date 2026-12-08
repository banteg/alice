"""Replay Pmove in the Intel and PowerPC modules of the original Mac updater."""

import argparse
import csv
import io
import math
import struct
from collections import Counter
from pathlib import Path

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
from unicorn import (
    UC_ARCH_PPC,
    UC_ARCH_X86,
    UC_HOOK_CODE,
    UC_MODE_32,
    UC_MODE_BIG_ENDIAN,
    UC_MODE_PPC32,
    Uc,
)
from unicorn.ppc_const import (
    UC_PPC_REG_1,
    UC_PPC_REG_3,
    UC_PPC_REG_FPR1,
    UC_PPC_REG_LR,
    UC_PPC_REG_MSR,
    UC_PPC_REG_PC,
)
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_FPCW

TRIG = {"_sin": math.sin, "_cos": math.cos, "_sqrt": math.sqrt}
RESULT, LOAD = BASE + 0x3040, BASE + 0x3050


def single(value):
    return struct.unpack(">f", struct.pack(">f", value))[0]


class MacWorld(World):
    """Map sections at original addresses. No bundle entry point or constructors."""

    def __init__(self, cpu, image):
        super().__init__(cpu, movement_symbols(image))
        if image.order != self.endian:
            raise ValueError("Incorrect Mac movement architecture")
        end = max(s.address + s.size for s in image.sections)
        if end >= BASE:
            raise ValueError("Unexpected Mac module address range")
        cpu.mem_map(0, (end + 4095) & ~4095)
        for section in image.sections:
            if section.size and section.kind != 1:  # S_ZEROFILL stays zero
                start = section.offset
                cpu.mem_write(section.address, image.data[start : start + section.size])
        self.used = Counter()
        self.visits = Counter()
        self.cases = {}
        for name, address in self.movement.items():
            cpu.hook_add(UC_HOOK_CODE, self.enter, name, address, address)
        self.stubs = {}
        for addr, stub, symbol in image.bindings():
            if stub:
                self.stubs[addr] = symbol
                cpu.mem_write(addr, self.ret)
            elif symbol.address:
                self.write(addr, "I", symbol.address)
        cpu.hook_add(
            UC_HOOK_CODE, self.dispatch, begin=min(self.stubs), end=max(self.stubs)
        )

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
        sym = self.stubs[address]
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


class Intel(MacWorld):
    # The Darwin i386 ABI aligns the stack immediately before CALL.
    stack = STACK - 4

    def __init__(self, image):
        super().__init__(Uc(UC_ARCH_X86, UC_MODE_32), image)
        self.cpu.reg_write(UC_X86_REG_FPCW, 0x037F)
        # Load the host math result into ST(0) and return to the caller.
        self.cpu.mem_write(LOAD, b"\xdd\x05" + struct.pack("<I", RESULT) + self.ret)

    def argument_fp(self, narrow):
        return self.read(self.cpu.reg_read(UC_X86_REG_ESP) + 4, "f" if narrow else "d")[
            0
        ]

    def result_fp(self, value):
        self.write(RESULT, "d", value)
        self.cpu.reg_write(self.pc, LOAD)


class PowerPC(MacWorld):
    endian = ">"
    pc = UC_PPC_REG_PC
    result = UC_PPC_REG_3
    ret = bytes.fromhex("4e800020")  # blr

    def __init__(self, image):
        super().__init__(Uc(UC_ARCH_PPC, UC_MODE_PPC32 | UC_MODE_BIG_ENDIAN), image)
        self.cpu.reg_write(UC_PPC_REG_MSR, 0x2000)  # enable floating point

    def prepare(self):
        self.cpu.reg_write(UC_PPC_REG_1, STACK)
        self.cpu.reg_write(UC_PPC_REG_LR, RETURN)
        self.cpu.reg_write(UC_PPC_REG_3, MOVE)

    def arguments(self, count):
        return tuple(self.cpu.reg_read(UC_PPC_REG_3 + i) for i in range(count))

    def argument_fp(self, narrow):
        bits = self.cpu.reg_read(UC_PPC_REG_FPR1)
        return struct.unpack(">d", struct.pack(">Q", bits))[0]

    def result_fp(self, value):
        bits = struct.unpack(">Q", struct.pack(">d", value))[0]
        self.cpu.reg_write(UC_PPC_REG_FPR1, bits)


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
        world = {"i386": Intel, "ppc": PowerPC}[arch](image)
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
