"""Compare native weighted alias selections with the original Alice demo engine."""

import argparse
import re
import struct
import subprocess
from pathlib import Path

from alias_evidence import ADDRESSES, demo_sections
from control import BINARY
from replay_random import STACK, STOP, THREAD
from survey import ROOT, load
from unicorn import UC_ARCH_X86, UC_MODE_32, Uc
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

LIST, SORTED, NODE, QUERY, OUTPUT = 0x14000, 0x14100, 0x14200, 0x15000, 0x15100
STRIDE = 256


def compare(data, lines):
    cpu = Uc(UC_ARCH_X86, UC_MODE_32)
    cpu.mem_map(THREAD, 0x6000)
    # Include the game's zero-initialized data, in particular the C locale
    # and the alias scratch array. Use the actual tolower, strncmp and CRT RNG.
    cpu.mem_map(0x400000, 0xB10000)
    sections = demo_sections(data)
    for name in (b".text", b".rdata", b".data"):
        base, blob = sections[name]
        cpu.mem_write(base, blob)
    draw = ADDRESSES["_rand"]
    seed = draw - 13

    def callee(at):
        if cpu.mem_read(at, 1) != b"\xe8":
            raise ValueError("Missing CRT thread storage call")
        return at + 5 + struct.unpack("<i", cpu.mem_read(at + 1, 4))[0]

    if callee(draw) != callee(seed):
        raise ValueError("Different CRT storage providers")
    cpu.mem_write(callee(draw), b"\xb8" + struct.pack("<I", THREAD) + b"\xc3")

    def call(address, *args):
        cpu.mem_write(STACK, struct.pack("<" + "I" * (len(args) + 1), STOP, *args))
        cpu.reg_write(UC_X86_REG_ESP, STACK)
        cpu.emu_start(address, STOP, count=10000)
        if cpu.reg_read(UC_X86_REG_EIP) != STOP:
            raise ValueError(f"Demo sound lookup did not return from {address:#x}")
        return cpu.reg_read(UC_X86_REG_EAX)

    nodes = ranges = picks = seeds = 0
    for line in lines:
        op, key, *fields = line.split()
        if op == "NODE":
            ptr = NODE + STRIDE * nodes
            cpu.mem_write(ptr, key.encode() + b"\0")
            cpu.mem_write(ptr + 160, struct.pack("<f", float(fields[0])))
            cpu.mem_write(SORTED + 4 * nodes, struct.pack("<I", ptr))
            nodes += 1
            cpu.mem_write(LIST + 36, struct.pack("<II", nodes, SORTED))
        elif op == "SEED":
            call(seed, int(key))
            seeds += 1
        elif op in ("RANGE", "PICK"):
            cpu.mem_write(QUERY, key.encode() + b"\0")
            if op == "RANGE":
                cpu.mem_write(OUTPUT, bytes(12))
                call(
                    ADDRESSES["_Alias_ListFindRandomRange"],
                    LIST,
                    QUERY,
                    OUTPUT,
                    OUTPUT + 4,
                    OUTPUT + 8,
                )
                actual = struct.unpack("<iif", cpu.mem_read(OUTPUT, 12))
                expected = tuple(map(float, fields))
                ranges += 1
            else:
                actual = call(ADDRESSES["_Alias_ListFindRandom"], LIST, QUERY)
                index = int(fields[0])
                expected = 0 if index == -1 else NODE + STRIDE * index + 32
                picks += 1
            if actual != expected:
                raise ValueError(
                    f"{line} at pick {picks}: demo {actual}, expected {expected}"
                )
        elif op != "ALIAS":
            raise ValueError(f"Unknown vector {line}")
    if (nodes, ranges, seeds, picks) != (7, 8, 5, 1280):
        raise ValueError("Incomplete alias vectors")
    print(
        f"{ranges} ranges and {picks} selections matched the original demo across {seeds} seeds"
    )


def playback(root):
    for edition in ("disc-2000", "win-2011"):
        text = (root / edition / "input/game.log").read_text(errors="replace")
        chosen = set(re.findall(r"^ALIAS impact_world (\S+)$", text, re.MULTILINE))
        played = set(re.findall(r"^EFFECT (\S+)$", text, re.MULTILINE))
        expected = {f"sound/weapon/cards/cards_hit_world{i}.wav" for i in (1, 2)}
        if not expected <= chosen & played:
            raise ValueError(f"Missing sound variation during {edition} play")
        print(f"{edition}: both card impact variants selected and started on the mixer")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=BINARY)
    parser.add_argument("--gameplay", type=Path, help="also check input campaign logs")
    args = parser.parse_args()
    data = load(ROOT / ".local/refs/demo-2000", "demo-2000", "alice.exe")
    lines = subprocess.check_output(
        [args.binary, "--alias-vectors"], text=True
    ).splitlines()
    compare(data, lines)
    if args.gameplay:
        playback(args.gameplay)


if __name__ == "__main__":
    main()
