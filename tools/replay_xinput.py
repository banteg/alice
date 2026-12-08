"""Exercise the original 2011 XInput routine with a virtual controller."""

import argparse
import csv
import math
import random
from pathlib import Path
from struct import pack, unpack
from typing import NamedTuple

from link_audit import image_parts
from probe_pmove import ROOT
from survey import load
from unicorn import UC_ARCH_X86, UC_HOOK_CODE, UC_MODE_32, Uc
from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_EIP,
    UC_X86_REG_ESP,
    UC_X86_REG_FPCW,
)
from xinput import ENTRY, STATE

STOP, STACK = 0x10000, 0x1F000
JOY1 = 185
MASKS = (32, 0, 0, 16, 1, 8, 2, 4, 0, 0, 256, 512, 32768, 8192, 4096, 16384)


class Pad(NamedTuple):
    buttons: int = 0
    lt: int = 0
    rt: int = 0
    lx: int = 0
    ly: int = 0
    rx: int = 0
    ry: int = 0
    packet: int = 0

    def data(self):
        return pack("<IHBBhhhh", self.packet, *self[:-1])


def single(value):
    return unpack("<f", pack("<f", value))[0]


def left(value):
    if abs(value) <= 7849:
        return 0
    adjusted = (abs(value) - 7849) * 32767 // (32767 - 7849)
    return adjusted if value > 0 else -adjusted


def right(x, y):
    length = single(math.sqrt(x * x + y * y))
    if length <= 8689:
        return 0, 0
    scale = min(32767, length) - 8689
    return int(single(x / length) * scale), int(single(-y / length) * scale)


def expected(old, pad, menu):
    axes = left(pad.lx), -left(pad.ly), *right(pad.rx, pad.ry)
    events = [(4, i, value) for i, value in enumerate(axes)]
    pressed = pad.buttons & ~old.buttons
    for i, mask in enumerate(MASKS):
        if (pad.buttons ^ old.buttons) & mask:
            events.append((1, JOY1 + i, int(bool(pad.buttons & mask))))
    for i, (before, after) in enumerate(((old.lt, pad.lt), (old.rt, pad.rt))):
        if (before > 16) != (after > 16):
            events.append((1, JOY1 + 8 + i, int(after > 16)))
    if menu:
        for i, (before, after) in enumerate(
            ((old.ly, pad.ly), (-old.ly, -pad.ly), (-old.lx, -pad.lx), (old.lx, pad.lx))
        ):
            if pressed & (1 << i) or before <= 20000 < after:
                events.append((1, 132 + i, 1))
        # Simultaneous A and B cancel only the extra menu actions.
        if pressed & 0x3000 in (0x1000, 0x2000):
            events.append((1, 13 if pressed & 0x1000 else 27, 1))
    if pressed & 16:
        events.append((1, 27, 1))
    return events


class Replay:
    def __init__(self, data, table):
        with table.open() as stream:
            (row,) = [
                r
                for r in csv.DictReader(stream, delimiter="\t")
                if (r["build"], r["module"], r["symbol"])
                == ("win-2011", "alice", ENTRY)
            ]
        self.entry = int(row["address"], 16)
        self.addresses = {
            k: int(v, 16) for k, v in (b.split("=") for b in row["targets"].split())
        }
        self.cpu = cpu = Uc(UC_ARCH_X86, UC_MODE_32)
        for start, raw, length in image_parts(data).values():
            cpu.mem_map(start, (length + 4095) & ~4095)
            cpu.mem_write(start, raw)
        cpu.mem_map(STOP, 0x10000)
        cpu.reg_write(UC_X86_REG_FPCW, 0x27F)
        if unpack("<16I", cpu.mem_read(self.addresses["_xinputButtons"], 64)) != MASKS:
            raise ValueError("Unexpected physical button mapping")
        for label in (
            "_XInputGetState@8",
            "_UI_BindActive",
            "_UI_MenuUp",
            "_Sys_QueEvent",
        ):
            a = self.addresses[label]
            cpu.hook_add(UC_HOOK_CODE, self.host, label, a, a)
        self.count = self.event_count = 0

    def host(self, cpu, address, size, name):
        sp = cpu.reg_read(UC_X86_REG_ESP)
        (ret,) = unpack("<I", cpu.mem_read(sp, 4))
        consumed = 0
        if name == "_XInputGetState@8":
            index, out = unpack("<II", cpu.mem_read(sp + 4, 8))
            if index or cpu.mem_read(out, 16) != bytes(16):
                raise ValueError("Expected an empty state and controller zero")
            if self.connected:
                cpu.mem_write(out, self.pad.data())
            result = 0 if self.connected else 1167
            consumed = 8
        elif name == "_Sys_QueEvent":
            when, kind, key, value, length, pointer = unpack(
                "<6i", cpu.mem_read(sp + 4, 24)
            )
            if when or length or pointer:
                raise ValueError("Unexpected event payload")
            self.events.append((kind, key, value))
            result = 0
        else:
            result = int(self.menu if name == "_UI_MenuUp" else self.binding)
        cpu.reg_write(UC_X86_REG_EAX, result)
        cpu.reg_write(UC_X86_REG_ESP, sp + 4 + consumed)
        cpu.reg_write(UC_X86_REG_EIP, ret)

    def check(self, old, pad, menu=False, binding=False, connected=True):
        cpu = self.cpu
        self.events = []
        self.menu, self.pad, self.binding, self.connected = (
            menu,
            pad,
            binding,
            connected,
        )
        cpu.mem_write(self.addresses[STATE], old.data())
        cpu.mem_write(STACK, pack("<I", STOP))
        cpu.reg_write(UC_X86_REG_ESP, STACK)
        cpu.emu_start(self.entry, STOP, count=3000)
        if (
            cpu.reg_read(UC_X86_REG_EIP) != STOP
            or cpu.reg_read(UC_X86_REG_ESP) != STACK + 4
            or cpu.reg_read(UC_X86_REG_EAX) != int(connected)
        ):
            raise ValueError("Unexpected controller return")
        active = connected and not binding
        want = expected(old, pad, menu) if active else []
        if self.events != want:
            raise ValueError(
                f"{old} to {pad} ({menu=}, {binding=}, {connected=}): "
                f"observed {self.events}, expected {want}"
            )
        if cpu.mem_read(self.addresses[STATE], 16) != (pad if active else old).data():
            raise ValueError("Unexpected previous controller state")
        self.count += 1
        self.event_count += len(want)


def exercise(replay, masks):
    neutral = Pad()
    held = Pad(0xFFFF, 127, 255, 21000, -26000, 32767, -32768, 47)
    for connected in (True, False):
        for binding in (True, False):
            for menu in (True, False):
                for old, pad in ((neutral, held), (held, held), (held, neutral)):
                    replay.check(old, pad, menu, binding, connected)
    limits = [
        0,
        1,
        7848,
        7849,
        7850,
        8688,
        8689,
        8690,
        19999,
        20000,
        20001,
        32766,
        32767,
    ]
    values = [-32768] + [-n for n in reversed(limits[1:])] + limits
    for x in values:
        for y in values:
            replay.check(neutral, Pad(lx=x, ly=y, rx=x, ry=y), True)
    for t in range(256):
        replay.check(Pad(lt=16, rt=17), Pad(lt=t, rt=t))
    rng = random.Random(2011)
    prev = neutral
    for i in range(4096):
        pad = Pad(
            rng.randrange(65536),
            rng.randrange(256),
            rng.randrange(256),
            *(rng.randrange(-32768, 32768) for _ in range(4)),
            i + 1,
        )
        replay.check(prev, pad, bool(i % 2))
        prev = pad
    for mask in range(masks):
        replay.check(Pad(mask ^ 65535), Pad(mask), True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=ROOT / ".local/refs/win-2011")
    p.add_argument("--table", type=Path, default=ROOT / "analysis/metadata.tsv")
    p.add_argument(
        "--quick", action="store_true", help="skip exhaustive button combinations"
    )
    args = p.parse_args()
    data = load(args.data, "win-2011", "bin/alice.exe")
    replay = Replay(data, args.table)
    masks = 0 if args.quick else 65536
    exercise(replay, masks)
    print(
        f"PASS {replay.count} controller states, {masks} button combinations, {replay.event_count} events"
    )


if __name__ == "__main__":
    main()
