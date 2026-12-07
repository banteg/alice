"""Check fixes against real BSP lighting, retail models and Mac OpenGL."""

import argparse
import itertools
import math
import re
import struct
import tempfile
from pathlib import Path
from zipfile import ZipFile

from control import BINARY
from playtest import MEDIA, ROOT
from session import drive, require


def pickup(media):
    """Find the closest nonblack sample in the *entire* retail light grid."""
    with ZipFile(media / "base/pak0.pk3") as pack:
        bsp = pack.read("maps/centipede1.bsp")

    def lump(index):
        start, size = struct.unpack_from("<II", bsp, 12 + 8 * index)
        return bsp[start : start + size]

    entities = re.findall(r"\{([^{}]*)\}", lump(14).decode("latin1"))
    (dice,) = [e for e in entities if '"Item_WeaponPickup_DemonDice"' in e]
    pos = tuple(map(float, re.search(r'"origin"\s+"([^"]+)"', dice)[1].split()))
    limits = struct.unpack_from("<6f", lump(13))
    axes = [
        range(math.ceil(lo / step) * step, math.floor(hi / step) * step + 1, step)
        for lo, hi, step in zip(limits[:3], limits[3:], (192, 192, 320))
    ]
    points = itertools.product(*reversed(axes))
    colors = struct.iter_unpack("3B5x", lump(16))
    lit = []
    for point, rgb in zip(points, colors, strict=True):
        if not any(rgb):
            continue
        xyz = point[::-1]
        require(
            any(abs(u - v) >= step for u, v, step in zip(pos, xyz, (192, 192, 320))),
            "Expected eight black samples around the pickup",
        )
        lit.append((math.dist(pos, xyz), rgb))
    return pos, min(lit)[1]


def lighting(binary, media, out):
    pos, rgb = pickup(media)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        _, text = drive(
            binary,
            media,
            Path(tmp),
            out,
            "centipede1",
            100,
            ["+set", "test_lightGrid", ",".join(map(str, pos)), "+map", "centipede1"],
            "centipede1",
            script=False,
        )
        coords = " ".join(f"{n:.1f}" for n in pos)
        require(
            f"LIGHT grid-nearest {coords} rgb=" + ",".join(map(str, rgb)) in text,
            "Wrong fallback for the dice pickup",
        )
        ambient = ",".join(f"{n * 0.5:.2f}" for n in rgb)
        require(
            f"LIGHT probe ambient={ambient}" in text, "Unexpected final grid ambient"
        )
        _, text = drive(
            binary,
            media,
            Path(tmp),
            out,
            "grounds1",
            170,
            ["+map", "grounds1"],
            "grounds1",
            script=False,
        )
        require(
            "LIGHT sphere near=0 exact=0 path=regular" in text,
            "Distant light changed shading",
        )
        require(
            re.search(r"LIGHT sphere near=[1-9]\d* exact=1 path=dynamic", text),
            "Missing nearby dynamic lighting",
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--out", type=Path, default=ROOT / "build/render")
    args = p.parse_args()
    for edition, path in MEDIA.items():
        out = args.out / edition
        out.mkdir(parents=True, exist_ok=True)
        media = ROOT / ".local/refs" / path
        lighting(args.binary, media, out)
        print(f"PASS {edition} light grid and near/far dynamic lighting")


if __name__ == "__main__":
    main()
