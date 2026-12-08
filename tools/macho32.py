"""Read the sections, nlist entries and indirect symbols of the Mac 1.1.2 images."""

from struct import unpack_from
from typing import NamedTuple


class Section(NamedTuple):
    segment: str
    name: str
    address: int
    size: int
    offset: int
    kind: int
    indirect: int
    stride: int


class Symbol(NamedTuple):
    name: str
    kind: int
    section: int
    desc: int
    address: int

    def defined_in(self, section):
        # Match nm's section entries, excluding STABS and undefined symbols.
        return self.kind & 0xEE == 0x0E and self.section == section


class Mach32:
    def __init__(self, data, order):
        self.data, self.order = data, order
        magic, cpu, _, _, count, size, _ = unpack_from(order + "7I", data)
        if magic != 0xFEEDFACE or (cpu, order) not in ((7, "<"), (18, ">")):
            raise ValueError("Expected a 32-bit i386 or PowerPC Mach-O image")
        self.sections = []
        self.indirect = ()
        symtab = None
        pos = 28
        for _ in range(count):
            cmd, length = unpack_from(order + "II", data, pos)
            if length < 8 or pos + length > 28 + size:
                raise ValueError("Invalid Mach-O load command length")
            if cmd == 1:  # LC_SEGMENT
                (n,) = unpack_from(order + "I", data, pos + 48)
                if length != 56 + n * 68:
                    raise ValueError("Invalid segment section count")
                for i in range(n):
                    self.sections.append(self.section(pos + 56 + 68 * i))
            elif cmd == 2:  # LC_SYMTAB
                symtab = unpack_from(order + "4I", data, pos + 8)
            elif cmd == 11:  # LC_DYSYMTAB
                base, items = unpack_from(order + "2I", data, pos + 56)
                self.indirect = unpack_from(f"{order}{items}I", data, base)
            pos += length
        if pos != 28 + size or not symtab:
            raise ValueError("Incomplete Mach-O load commands")
        self.symbols = list(self.nlist(*symtab))

    def section(self, pos):
        name, segment, address, size, offset, _, _, _, flags, first, stride = (
            unpack_from(self.order + "16s16s9I", self.data, pos)
        )
        kind = flags & 255
        if size and kind != 1 and (not offset or offset + size > len(self.data)):
            raise ValueError("Section lies outside the file")
        return Section(
            segment.rstrip(b"\0").decode(),
            name.rstrip(b"\0").decode(),
            address,
            size,
            offset,
            kind,
            first,
            stride,
        )

    def nlist(self, offset, count, strings, size):
        end = strings + size
        if end > len(self.data) or offset + count * 12 > len(self.data):
            raise ValueError("Truncated Mach-O symbol table")
        for i in range(count):
            index, kind, section, desc, address = unpack_from(
                self.order + "IBBHI", self.data, offset + i * 12
            )
            if index >= size:
                raise ValueError("Invalid Mach-O string table index")
            start = strings + index
            name = self.data[start : self.data.index(b"\0", start, end)].decode()
            yield Symbol(name, kind, section, desc, address)

    def code(self):
        (index,) = [
            i
            for i, s in enumerate(self.sections, 1)
            if (s.segment, s.name) == ("__TEXT", "__text")
        ]
        return (sym for sym in self.symbols if sym.defined_in(index))

    def bindings(self):
        """Yield each symbol stub and lazy or non-lazy pointer by nlist index."""
        for s in self.sections:
            if s.kind not in (6, 7, 8):
                continue
            stub = s.kind == 8
            stride = s.stride if stub else 4
            if (
                not stride
                or s.size % stride
                or s.indirect + s.size // stride > len(self.indirect)
            ):
                raise ValueError("Invalid indirect symbol section")
            for i in range(s.size // stride):
                index = self.indirect[s.indirect + i]
                if index & 0xC0000000:  # INDIRECT_SYMBOL_LOCAL or ABS
                    continue
                if index >= len(self.symbols):
                    raise ValueError("Invalid indirect symbol index")
                yield s.address + i * stride, stub, self.symbols[index]
