"""Run the original seed and draw routines, substituting only CRT thread storage."""

import argparse
import json
import struct
import subprocess
from pathlib import Path

from probe_pmove import ROOT, sections, u32, verify
from unicorn import UC_ARCH_X86, UC_MODE_32, Uc
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

# Absolute entry points in the pinned images. The disc executable is protected
# and excluded. Its game and client libraries can be measured separately.
ENTRIES = [
    ("demo-2000", "alice.exe", 0x004E7498, 0x004E74A5),
    ("demo-2000", "demo/fgamex86.dll", 0x101623A2, 0x101623AF),
    ("demo-2000", "demo/cgamex86.dll", 0x3003BA5C, 0x3003BA69),
    ("disc-2000", "base/fgamex86.dll", 0x10178362, 0x1017836F),
    ("disc-2000", "base/cgamex86.dll", 0x3003BA5C, 0x3003BA69),
    ("win-2011", "bin/alice.exe", 0x004D4F47, 0x004D4F59),
    ("win-2011", "bin/fgamex86.dll", 0x10109FC4, 0x10109FD6),
    ("win-2011", "bin/cgamex86.dll", 0x30033666, 0x30033678),
]
THREAD, STOP, STACK = 0x10000, 0x11000, 0x12F00


def compare(data, seed_fn, draw_fn, vectors):
    pe = u32(data, 60)
    count, size = struct.unpack_from("<H12xH", data, pe + 6)
    base = u32(data, pe + 52)
    [(rva, code)] = [
        (rva, blob)
        for name, rva, blob, _, _ in sections(data, pe + 24 + size, count)
        if name == b".text"
    ]
    cpu = Uc(UC_ARCH_X86, UC_MODE_32)
    cpu.mem_map(base + rva, (len(code) + 4095) & ~4095)
    cpu.mem_write(base + rva, code)
    cpu.mem_map(THREAD, 0x3000)

    # Both routines call the same helper to obtain a per-thread state pointer.
    def target(at):
        if cpu.mem_read(at, 1) != b"\xe8":
            raise ValueError(f"Expected a call at {at:#x}")
        return at + 5 + struct.unpack("<i", cpu.mem_read(at + 1, 4))[0]

    helper = target(draw_fn)
    if target(draw_fn - 13) != helper:
        raise ValueError("Different thread storage helpers")
    cpu.mem_write(helper, b"\xb8" + struct.pack("<I", THREAD) + b"\xc3")

    def call(entry, argument=0):
        cpu.mem_write(STACK, struct.pack("<II", STOP, argument))
        cpu.reg_write(UC_X86_REG_ESP, STACK)
        cpu.emu_start(entry, STOP, count=40)
        if cpu.reg_read(UC_X86_REG_EIP) != STOP:
            raise ValueError(f"Did not return from {entry:#x}")
        return cpu.reg_read(UC_X86_REG_EAX)

    for seed, *expected in vectors:
        call(seed_fn, seed)
        for n, native in enumerate(expected):
            original = call(draw_fn)
            if original != native:
                raise ValueError(
                    f"seed {seed} draw {n}: x86 {original}, native {native}"
                )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=ROOT / "build/port/random_test")
    args = p.parse_args()
    lines = subprocess.check_output([args.binary, "--vectors"], text=True).splitlines()
    vectors = [list(map(int, line.split())) for line in lines]
    if [row[0] for row in vectors] != [0, 1, 1001, 2**31, 2**32 - 1] or any(
        len(row) != 257 for row in vectors
    ):
        raise ValueError("Incomplete native vectors")
    pins = json.loads((ROOT / "decomp/builds.json").read_text())
    for edition, image, seed_fn, draw_fn in ENTRIES:
        path = ROOT / ".local/refs" / edition / image
        data = verify(
            path.read_bytes(), pins[edition]["images"][image]["sha256"], image
        )
        compare(data, seed_fn, draw_fn, vectors)
        print(f"PASS {edition}/{image} at {draw_fn:#010x} · 5 seeds × 256 draws")


if __name__ == "__main__":
    main()
