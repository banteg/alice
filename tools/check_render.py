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


def textures(binary, media, out, original):
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        profile = Path(tmp)
        base = profile / "base"
        base.mkdir()
        # Synthetic non-power-of-two texture. The high-quality path needs
        # twice as many columns as the original resampler's row buffers.
        with ZipFile(base / "z-render.pk3", "w") as pack:
            header = struct.pack("<iii", 1536, 32, 0)
            pixels = bytes(range(256)) * (1536 * 32 * 4 // 256)
            pack.writestr("models/alice/body.ftx", header + pixels)
        settings = []
        if original:
            settings = [
                "+set",
                "r_roundImagesDown",
                "1",
                "+set",
                "r_textureMode",
                "GL_LINEAR_MIPMAP_NEAREST",
                "+set",
                "cg_particledistanceratio",
                "150",
                "+set",
                "r_ext_max_anisotropy",
                "1",
                "+set",
                "r_primitives",
                "0",
                "+set",
                "r_lodbias",
                "0",
                "+set",
                "r_lodCurveError",
                "250",
                "+set",
                "r_subdivisions",
                "4",
                "+set",
                "r_swapInterval",
                "0",
            ]
        _, text = drive(
            binary,
            media,
            profile,
            out,
            "legacy" if original else "quality",
            150,
            [*settings, "+map", "centipede1"],
            "centipede1",
            script=False,
        )
        for image in ("*fog", "*scratch", "*lightmap0", "gfx/2d/proj_lobe.tga"):
            require(
                f"TEXTURE {image} wrap=812f,812f " in text,
                f"Wrong edge mode on {image}",
            )
        size, filtering, ratio = (1024, "2701", 150) if original else (2048, "2703", 0)
        defaults = (
            "primitives=0 bias=0 curve=250 subdivisions=4 vsync=0"
            if original
            else "primitives=2 bias=-2 curve=4096 subdivisions=1 vsync=1"
        )
        sampling = re.search(
            rf"QUALITY {defaults} anisotropy=([\d.]+) max=([\d.]+)", text
        )
        require(sampling, "Missing renderer quality settings")
        actual, maximum = map(float, sampling.groups())
        expected = 1.0 if original else min(16.0, maximum)
        require(
            maximum >= 1 and (actual == expected or (not actual and maximum == 1)),
            f"Unexpected anisotropy {actual}, device maximum {maximum}",
        )
        require(
            re.search(r"TEXTURE \*scratch .* anisotropy=1\.00\n", text),
            "Anisotropy applied to a non-mipmapped texture",
        )
        require(
            re.search(
                r"TEXTURE models/alice/body\.\w+ wrap=\S+ "
                rf"size={size}x32 filter={filtering} anisotropy={expected:.2f}\n",
                text,
            ),
            "Unexpected texture dimensions or filtering",
        )
        require(f"PARTICLES distance={ratio}\n" in text, "Particle setting was ignored")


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
        for original in (False, True):
            textures(args.binary, media, out, original)
        print(
            f"PASS {edition} lighting, texture edges, scaling, filtering and particles"
        )


if __name__ == "__main__":
    main()
