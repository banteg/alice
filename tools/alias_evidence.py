"""Check the reconstructed sound picker at its linked 2000 demo addresses."""

import struct

from probe_pmove import REL32, coff, sections, u32

# The demo engine omits a base-relocation directory. Pin the independent
# observations instead of treating the survey's masked operands as matches.
ADDRESSES = {
    "_randweight": 0x423690,
    "_Alias_ListFindRandom": 0x4236B0,
    "_Alias_ListFindRandomRange": 0x423760,
    "_Alias_ListSort": 0x422E20,
    "_rand": 0x4E74A5,
    "_tolower": 0x4E7326,
    "_strncmp": 0x4E7460,
    "_found": 0x532928,
    "__real@4@3ff08000000000000000": 0x4FF9F0,
}


def demo_sections(data):
    pe = u32(data, 60)
    count, size = struct.unpack_from("<H12xH", data, pe + 6)
    base = u32(data, pe + 52)
    return {
        name: (base + rva, blob)
        for name, rva, blob, _, _ in sections(data, pe + 24 + size, count)
    }


def compare_aliases(data, obj):
    bodies, _ = coff(obj, 0x000A20FF)
    parts = demo_sections(data)
    base, code = parts[b".text"]
    ro, constants = parts[b".rdata"]
    scale = ADDRESSES["__real@4@3ff08000000000000000"] - ro
    if struct.unpack_from("<f", constants, scale) != (1 / 32768,):
        raise ValueError("Unexpected original alias scale")
    total = links = 0
    for symbol in (
        "_randweight",
        "_Alias_ListFindRandom",
        "_Alias_ListFindRandomRange",
    ):
        original = ADDRESSES[symbol]
        raw, refs = bodies[symbol]
        linked = bytearray(raw)
        for offset, target, kind in refs:
            operand = ADDRESSES[target] + u32(raw, offset)
            if kind == REL32:
                operand -= original + offset + 4
            struct.pack_into("<I", linked, offset, operand & 0xFFFFFFFF)
        start = original - base
        if linked != code[start : start + len(linked)]:
            raise ValueError(f"Linked demo code differs for {symbol}")
        total += len(raw)
        links += len(refs)
    if (total, links) != (752, 13):
        raise ValueError(
            f"Unexpected alias comparison size {total}, references {links}"
        )
    print("Demo sound aliases: 3 linked bodies, 752 bytes, 13 references", flush=True)
