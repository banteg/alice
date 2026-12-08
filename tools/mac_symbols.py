"""Inventory the official Alice 1.1.2 Mac update without installing it.

Requires Python 3 and 7z or 7zz. The only supported input is the public DMG at
https://www.application-systems.de/download/alice/AliceMac1.1.2.dmg
All archive members stay in memory. Optional TSVs contain raw Mach-O names and
unslid virtual addresses, which are specific to each binary and architecture.
"""

import argparse
import csv
import gzip
import hashlib
import shutil
import struct
import subprocess
from pathlib import Path

from macho32 import Mach32

SHA256 = "8d3da2e12551383807e3fb60073bd0c26c05b54910b3d3099adf043dcd76b69e"
DMG = Path(__file__).resolve().parents[1] / ".local/refs/mac-1.1.2/AliceMac1.1.2.dmg"
MODULES = {
    "American McGee's Alice™": "engine",
    "AliceLib": "game",
    "AliceLib DEBUG": "game-debug",
    "ClientLib": "client",
    "ClientLib DEBUG": "client-debug",
}


def binaries(dmg):
    sevenzip = shutil.which("7zz") or shutil.which("7z")
    if not sevenzip:
        raise SystemExit("Install 7zz or 7z to read the DMG.")
    packed = subprocess.check_output(
        [sevenzip, "e", "-so", "-r", str(dmg.resolve()), "Archive.pax.gz"]
    )
    # The installer uses old ASCII cpio (odc), despite the .pax.gz suffix.
    data = gzip.decompress(packed)
    pos = 0
    while data[pos : pos + 6] == b"070707":
        length = int(data[pos + 59 : pos + 65], 8)
        size = int(data[pos + 65 : pos + 76], 8)
        pos += 76
        name = data[pos : pos + length - 1].decode()
        pos += length
        if "/MacOS/" in name:
            yield MODULES[name.rsplit("/", 1)[-1]], data[pos : pos + size]
        pos += size


def slices(binary):
    magic, count = struct.unpack_from(">II", binary)
    if magic != 0xCAFEBABE:
        raise ValueError("Expected a universal Mach-O binary")
    for i in range(count):
        cpu, _, offset, size, _ = struct.unpack_from(">5I", binary, 8 + 20 * i)
        arch, order = {7: ("i386", "<"), 18: ("ppc", ">")}[cpu]
        yield arch, order, binary[offset : offset + size]


def images(dmg):
    if hashlib.sha256(dmg.read_bytes()).hexdigest() != SHA256:
        raise ValueError(f"Expected AliceMac1.1.2.dmg with SHA-256 {SHA256}")
    seen = set()
    for module, binary in binaries(dmg):
        for arch, order, data in slices(binary):
            if (module, arch) in seen:
                raise ValueError("Duplicate universal binary slice")
            seen.add((module, arch))
            yield module, arch, Mach32(data, order)
    if len(seen) != 10:
        raise ValueError("Expected five Mac binaries and both architectures")


def symbols(image):
    for sym in image.code():
        yield f"0x{sym.address:08x}", "T" if sym.kind & 1 else "t", sym.name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dmg", type=Path, nargs="?", default=DMG)
    parser.add_argument(
        "--out", type=Path, help="Create a new directory for symbol TSVs"
    )
    args = parser.parse_args()
    try:
        tables = {
            (module, arch): sorted(symbols(image))
            for module, arch, image in images(args.dmg)
        }
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if len(tables) != 10 or not all(tables.values()):
        parser.error("Could not read all five binaries and both architectures")
    if args.out:
        try:
            args.out.mkdir()
        except OSError as exc:
            parser.error(str(exc))
    print("module\tarch\ttext_symbols\tdistinct_addresses")
    for (module, arch), rows in sorted(tables.items()):
        print(module, arch, len(rows), len({r[0] for r in rows}), sep="\t")
        if args.out:
            with (args.out / f"{module}-{arch}.tsv").open("x", newline="") as out:
                writer = csv.writer(out, delimiter="\t", lineterminator="\n")
                writer.writerow(("address", "type", "symbol"))
                writer.writerows(rows)


if __name__ == "__main__":
    main()
