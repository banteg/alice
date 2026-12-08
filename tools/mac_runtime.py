"""Load one 32-bit Mac image into Unicorn at its original virtual addresses."""

import struct

from unicorn import (
    UC_ARCH_PPC,
    UC_ARCH_X86,
    UC_MODE_32,
    UC_MODE_BIG_ENDIAN,
    UC_MODE_PPC32,
    Uc,
)
from unicorn.ppc_const import (
    UC_PPC_REG_1,
    UC_PPC_REG_3,
    UC_PPC_REG_LR,
    UC_PPC_REG_MSR,
    UC_PPC_REG_PC,
)
from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_EIP,
    UC_X86_REG_ESP,
    UC_X86_REG_FPCW,
)


class Module:
    """Map data, bind internal pointers and implement the two integer call conventions.

    Never enter a process or load a host library. The caller decides which
    original routines to run and must explicitly handle every stub it reaches.
    """

    def __init__(self, image, limit):
        self.order = image.order
        self.powerpc = image.order == ">"
        if self.powerpc:
            cpu = Uc(UC_ARCH_PPC, UC_MODE_PPC32 | UC_MODE_BIG_ENDIAN)
            cpu.reg_write(UC_PPC_REG_MSR, 0x2000)  # enable floating point
            self.pc, self.result = UC_PPC_REG_PC, UC_PPC_REG_3
            self.ret = bytes.fromhex("4e800020")  # blr
        else:
            cpu = Uc(UC_ARCH_X86, UC_MODE_32)
            cpu.reg_write(UC_X86_REG_FPCW, 0x037F)
            self.pc, self.result = UC_X86_REG_EIP, UC_X86_REG_EAX
            self.ret = b"\xc3"
        self.cpu = cpu
        end = max(s.address + s.size for s in image.sections)
        if not 0 < end <= limit:
            raise ValueError("Unexpected Mac module address range")
        cpu.mem_map(0, (end + 4095) & ~4095)
        for section in image.sections:
            if section.size and section.kind != 1:  # S_ZEROFILL stays zero
                start = section.offset
                cpu.mem_write(section.address, image.data[start : start + section.size])
        self.stubs = {}
        for addr, stub, symbol in image.bindings():
            if stub:
                self.stubs[addr] = symbol
                cpu.mem_write(addr, self.ret)
            elif symbol.address:
                cpu.mem_write(addr, struct.pack(self.order + "I", symbol.address))

    def words(self, addr, count):
        return struct.unpack(
            self.order + f"{count}I", self.cpu.mem_read(addr, count * 4)
        )

    def arguments(self, count):
        if self.powerpc:
            if count > 8:
                raise ValueError("Stack arguments outside the PowerPC replay model")
            return tuple(self.cpu.reg_read(UC_PPC_REG_3 + i) for i in range(count))
        return self.words(self.cpu.reg_read(UC_X86_REG_ESP) + 4, count)

    def prepare(self, stack, stop, *args):
        if stack % 16 or len(args) > 8:
            raise ValueError("Expected an aligned Darwin stack and up to eight words")
        if self.powerpc:
            self.cpu.reg_write(UC_PPC_REG_1, stack)
            self.cpu.reg_write(UC_PPC_REG_LR, stop)
            for i, value in enumerate(args):
                self.cpu.reg_write(UC_PPC_REG_3 + i, value)
        else:
            # The Darwin i386 ABI aligns the stack immediately before CALL.
            frame = struct.pack(f"<{len(args) + 1}I", stop, *args)
            self.cpu.mem_write(stack - 4, frame)
            self.cpu.reg_write(UC_X86_REG_ESP, stack - 4)
