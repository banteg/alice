"""Exercise GL multisample resolves, supersampling and logical-pixel readback."""

import re
import struct

from control import BINARY
from playtest import ROOT, check_parser, editions, temporary_profile
from session import drive, require, save_files

TARGET = re.compile(
    r"^TARGET output=(\d+)x(\d+) scene=(\d+)x(\d+) samples=(\d+) limit=(\d+) active=(\d+)$",
    re.MULTILINE,
)
EDGE = re.compile(
    r"^EDGE clipped=0 inside=255 edge=(\d+) outside=0 depth=0.5000 stencil=53 error=0$",
    re.MULTILINE,
)
MODES = ((1, 0), (2, 0), (2, 16), (1, 16), (1, 0), (1.5, 0), (1.5, 4))


def exercise(binary, media, out, w, h, extensions=True):
    with temporary_profile(out) as profile:
        name = f"{w}x{h}" if extensions else "fallback"
        args = [
            "+set",
            "test_targets",
            "1",
            "+set",
            "r_ignoreGLErrors",
            "0",
            "+set",
            "r_allowExtensions",
            str(int(extensions)),
            "+map",
            "gvillage",
        ]
        rows, text = drive(
            binary,
            media,
            profile,
            out,
            name,
            130,
            args,
            script=ROOT / "tests/port/antialias.txt",
            size=f"{w}x{h}",
        )
        targets = TARGET.findall(text)
        edges = list(map(int, EDGE.findall(text)))
        require(
            len(targets) == len(MODES) == len(edges),
            f"Missing mode or GL readback in {name}: {targets} {edges}",
        )
        for target, edge, (scale, requested) in zip(targets, edges, MODES, strict=True):
            width, height, sw, sh, samples, limit, active = map(int, target)
            if not extensions:
                require(limit == 0, "Extension policy was ignored")
                scale, requested = 1, 0
            elif requested:
                require(limit >= 2, "Expected multisampling on Mac")
            supported = min(requested, limit)
            count = 0 if supported < 2 else 1 << (supported.bit_length() - 1)
            require(
                (width, height) == (w, h)
                and (sw, sh) == (int(w * scale + 0.5), int(h * scale + 0.5)),
                f"Wrong dimensions {target}",
            )
            require(
                samples == count and active == bool(count or scale > 1),
                f"Unexpected filtering {target}",
            )
            require(
                (0 < edge < 255) if active else edge in (0, 255),
                f"Incorrect diagonal {edge} in {target}",
            )
        require(
            int(rows["after"]["health"]) > 0, "Player unavailable after mode changes"
        )
        save_files(profile, "quicksave")
        tga = (profile / "base/screenshots/check.tga").read_bytes()
        require(
            struct.unpack_from("<HHB", tga, 12) == (w, h, 24)
            and len(tga) == 18 + w * h * 3
            and len(set(tga[18:])) > 64,
            "Screenshot was empty or used scene dimensions",
        )
        require(
            struct.unpack_from(">II", (out / f"{name}.png").read_bytes(), 16) == (w, h),
            "Wrong capture size",
        )
        print(f"PASS {name} coverage {edges}, depth, stencil, save and screenshot")


def main():
    p = check_parser(__doc__, "antialias", BINARY)
    args = p.parse_args()
    for edition, media, out in editions(args):
        exercise(args.binary, media, out, 640, 480)
        exercise(args.binary, media, out, 641, 481)
        exercise(args.binary, media, out, 1366, 768)
        exercise(args.binary, media, out, 640, 480, False)


if __name__ == "__main__":
    main()
