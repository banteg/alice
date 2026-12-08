"""Read exported addresses and import slots from the pinned 32-bit PE images."""

from struct import unpack_from
from typing import NamedTuple

from probe_pmove import sections, u32


class Export(NamedTuple):
    ordinal: int
    address: int


class Import(NamedTuple):
    library: str
    target: str | int
    address: int


class Image:
    """Use file-backed section bytes only. All public addresses include ImageBase."""

    def __init__(self, data):
        pe = u32(data, 60)
        count, size = unpack_from("<H12xH", data, pe + 6)
        if (
            data[pe : pe + 6] != b"PE\0\0\x4c\x01"
            or size < 112
            or data[pe + 24 : pe + 26] != b"\x0b\x01"
        ):
            raise ValueError("Expected a PE32 i386 image")
        self.base = u32(data, pe + 52)
        self.directories = data[pe + 120 : pe + 24 + size]
        offset = pe + 24 + size
        self.areas = [
            (rva, raw, u32(data, offset + i * 40 + 8))
            for i, (_, rva, raw, _, _) in enumerate(sections(data, offset, count))
        ]

    def read(self, rva, length):
        for start, raw, _ in self.areas:
            i = rva - start
            if 0 <= i <= len(raw) - length:
                return raw[i : i + length] if length else raw[i : raw.index(0, i)]
        raise ValueError(f"Unmapped RVA {rva:#x}")

    def imports(self):
        """Return unbound IAT slots, keeping ordinal lookups distinct from hints."""
        rva, length = unpack_from("<II", self.directories, 8)
        seen = set()
        if not rva or length < 20:
            raise ValueError("Missing import directory")
        for offset in range(0, length - 19, 20):
            descriptor = self.read(rva + offset, 20)
            if descriptor == bytes(20):
                return
            lookup, _, _, name, iat = unpack_from("<5I", descriptor)
            if not name or not iat:
                raise ValueError("Incomplete import descriptor")
            library = self.read(name, 0).decode("ascii")
            if not library:
                raise ValueError("Missing import DLL name")
            i = 0
            while True:
                value = u32(self.read((lookup or iat) + i, 4), 0)
                slot = iat + i
                if slot in seen or value != u32(self.read(slot, 4), 0):
                    raise ValueError("Overlapping or bound PE imports")
                seen.add(slot)
                if not value:
                    break
                if value & 0x80000000:
                    if value & 0x7FFF0000:
                        raise ValueError("Invalid import ordinal")
                    target = value & 0xFFFF
                else:
                    # The first word is only a hint into the DLL's name table.
                    target = self.read(value + 2, 0).decode("ascii")
                    if not target:
                        raise ValueError("Empty imported name")
                yield Import(library, target, self.base + slot)
                i += 4
        raise ValueError("Unterminated import directory")

    def exports(self):
        start, length = unpack_from("<II", self.directories)
        if not start or length < 40:
            raise ValueError("Missing export directory")
        first, count, names, functions, pointers, indices = unpack_from(
            "<6I", self.read(start, 40), 16
        )
        if not names or not count:
            raise ValueError("Missing named exports")
        entries = self.read(functions, count * 4)
        labels = self.read(pointers, names * 4)
        ordinals = self.read(indices, names * 2)
        exports = {}
        for i in range(names):
            name = self.read(u32(labels, i * 4), 0).decode("ascii")
            index = unpack_from("<H", ordinals, i * 2)[0]
            if not name or name in exports or index >= count:
                raise ValueError("Invalid export name or ordinal")
            rva = u32(entries, index * 4)
            if not rva or start <= rva < start + length:
                raise ValueError(f"Empty or forwarded export {name}")
            # A named zero-initialized variable can live in the virtual tail.
            if not any(a <= rva < a + n for a, _, n in self.areas):
                raise ValueError(f"Unmapped export {name}")
            exports[name] = Export(first + index, self.base + rva)
        return exports
