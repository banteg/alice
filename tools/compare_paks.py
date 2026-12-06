"""Check the two base pack fingerprints and inventory the 2011 texture overlay."""

import argparse
import csv
import hashlib
import json
import sys
import zlib
from pathlib import Path
from zipfile import ZipFile

PINS = json.loads(
    (Path(__file__).resolve().parents[1] / "decomp/builds.json").read_text()
)


def read_pack(root, build, name):
    path = root / name
    pin = PINS[build]["images"][name]
    with path.open("rb") as src:
        if hashlib.file_digest(src, "sha256").hexdigest() != pin["sha256"]:
            raise ValueError(f"unexpected pack: {path}")
    with ZipFile(path) as archive:
        bad = archive.testzip()
        if bad:
            raise ValueError(f"bad member: {bad}")
        return [entry for entry in archive.infolist() if not entry.is_dir()]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--disc", type=Path, required=True)
    p.add_argument("--remaster", type=Path, required=True)
    p.add_argument(
        "--disc-tail", type=Path, help="final 1 MiB of disc pak0, if partial"
    )
    args = p.parse_args()
    common = read_pack(args.remaster, "win-2011", "bin/base/pak0.pk3")
    large = read_pack(args.disc, "disc-2000", "base/pak1_large.pk3")
    overlay = read_pack(args.remaster, "win-2011", "bin/base/pak5_mod.pk3")
    retail = PINS["retail-2000"]["images"]["base/pak0.pk3"]
    if retail != PINS["win-2011"]["images"]["bin/base/pak0.pk3"]:
        raise ValueError("different published base fingerprint")
    with (args.remaster / "bin/base/pak0.pk3").open("rb") as src:
        src.seek(-(1 << 20), 2)
        tail = src.read()
    if args.disc_tail:
        if args.disc_tail.read_bytes() != tail:
            raise ValueError("different disc pak0 tail")
    else:
        read_pack(args.disc, "retail-2000", "base/pak0.pk3")
    metadata = PINS["win-2011"]["archive_metadata_only"]["bin/base/pak1_large.pk3"]
    with (args.disc / "base/pak1_large.pk3").open("rb") as src:
        crc = 0
        while chunk := src.read(1 << 20):
            crc = zlib.crc32(chunk, crc)
        if {"bytes": src.tell(), "crc32": f"{crc:08x}"} != metadata:
            raise ValueError("different large pack metadata")
    for ext in [".bsp", ".scr"]:
        print(
            ext, sum(f.filename.lower().endswith(ext) for f in common), file=sys.stderr
        )
    base = {f.filename.lower(): f for f in common + large}
    out = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    out.writerow(["overlay_path", "overlay_crc32", "base_path", "base_crc32", "result"])
    for f in overlay:
        original = base.get(f.filename.lower())
        status = "no-path"
        if original:
            status = "same-crc" if original.CRC == f.CRC else "changed"
        out.writerow(
            [
                f.filename,
                f"{f.CRC:08x}",
                original.filename if original else "",
                f"{original.CRC:08x}" if original else "",
                status,
            ]
        )


if __name__ == "__main__":
    main()
