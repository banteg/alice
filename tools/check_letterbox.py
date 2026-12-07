"""Verify letterbox removal through a real menu, movie, cutscene and return to play."""

import argparse
import math
import re
from pathlib import Path

from check_widescreen import capture, pixels
from control import BINARY
from playtest import MEDIA, ROOT
from session import require


def projection(log, width, height, enabled):
    rows = re.findall(
        r"^FOV time=(\d+) cinematic=(\d) bars=(\d+) source=([\d.]+) x=([\d.]+) y=([\d.]+)$",
        log,
        re.MULTILINE,
    )
    seen = set()
    for time, scene, bars, source, x, y in rows:
        angle = math.radians(float(source)) / 2
        horizontal = 2 * math.atan(math.tan(angle) * (width / height) / (4 / 3))
        if scene == "1" and not enabled:
            horizontal /= 1.11
        vertical = 2 * math.atan(math.tan(horizontal / 2) * height / width)
        for value, expected in [(x, horizontal), (y, vertical)]:
            require(
                abs(float(value) - math.degrees(expected)) < 0.0001,
                f"Unexpected projection at {time}: {x} by {y} from {source}",
            )
        if scene == "1" and int(bars) > 0:
            seen.add("scene")
        if scene == "0" and "scene" in seen:
            seen.add("play")
    require("play" in seen, "Missing cutscene or return to gameplay")
    return [row[:4] for row in rows]


def check(binary, media, out, w, h):
    original, full = out / "original", out / "full"
    trace = ["+set", "test_traceFov", "1"]
    a = capture(binary, media, original, w, h, commands=trace)
    b = capture(
        binary, media, full, w, h, commands=trace + ["+set", "cg_letterbox", "0"]
    )
    before = projection(a, w, h, True)
    after = projection(b, w, h, False)
    require(before == after, "Changing letterbox altered the source camera")
    for name in ("menu", "movie", "game", "pause"):
        require(
            pixels(original / f"{name}.png") == pixels(full / f"{name}.png"),
            f"Letterbox affected {name}",
        )
    size = 3 * w * (h // 25)
    for folder in (original, full):
        rgb = pixels(folder / "scene.png")
        for band in (rgb[:size], rgb[-size:]):
            if folder == original:
                require(not any(band), "Expected black upper and lower bars")
            else:
                require(sum(band) / size > 4, "Missing image under letterbox")
    print(f"PASS {out.parent.name} {w}x{h} — {len(before)} views, bars and return to play")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--out", type=Path, default=ROOT / "build/letterbox")
    args = p.parse_args()
    for edition, path in MEDIA.items():
        for w, h in [(640, 480), (1280, 720)]:
            check(
                args.binary,
                ROOT / ".local/refs" / path,
                args.out.resolve() / edition / f"{w}x{h}",
                w,
                h,
            )


if __name__ == "__main__":
    main()
