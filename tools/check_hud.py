"""Check the console HUD against the same retail game with edge-mounted vials."""

import argparse
from pathlib import Path

from check_widescreen import capture, crop, mean_error, pixels, vial
from control import BINARY
from playtest import MEDIA, ROOT
from session import require


def compare(a, b, w, h):
    for name in ("menu", "difficulty", "movie", "scene", "pause"):
        require(
            pixels(a / f"{name}.png") == pixels(b / f"{name}.png"),
            f"HUD changed {name}",
        )

    old, new = (pixels(p / "game.png") for p in (a, b))
    before, after = (pixels(p / "quicksave.png") for p in (a, b))
    if 3 * w == 4 * h:
        require(old == new and before == after, "Console layout changed 4:3")
        return

    # The original draws a 3D model in each translated viewport. Compare
    # the opaque inner strips, allowing one pixel of GL viewport rounding.
    inset = round(w / 17 * (w / h) / (16 / 9))
    for right in (False, True):
        expected = vial(old, w, h, right)
        dx = -inset if right else inset
        require(
            mean_error(expected, vial(new, w, h, right)) > 8
            and min(
                mean_error(expected, vial(new, w, h, right, dx + x, -round(h / 10) + y))
                for x in (-1, 0, 1)
                for y in (-1, 0, 1)
            )
            < 3,
            f"Wrong {'right' if right else 'left'} vial inset",
        )

    # In the upper band between the vials only the save camera should
    # change. Check its old and new bounds independently, even if they overlap.
    left = (w - 4 * h // 3) // 2
    x, y, side = w // 6, int(h / 14.25), round(h * 64 / 480)
    start, stop = min(left, x) - 8, max(left, x) + side + 8
    bottom = y + side + 8
    delta = [
        (i % w, i // w)
        for i in range(bottom * w)
        if start <= i % w < stop
        and any(abs(before[3 * i + j] - after[3 * i + j]) > 8 for j in range(3))
    ]
    require(
        len(delta) > side * side // 3
        and all(
            (left <= u < left + side and v < side)
            or (x <= u <= x + side and y <= v <= y + side)
            for u, v in delta
        )
        and min(v for _, v in delta) < 6
        and max(v for _, v in delta) >= y + side - 6
        and min(u for u, _ in delta) <= min(left, x) + 8
        and max(u for u, _ in delta) >= max(left, x) + side - 8,
        "Unexpected quicksave camera position",
    )
    for src, dst in ((old, new), (before, after)):
        require(
            crop(src, w, w // 3, w // 3) == crop(dst, w, w // 3, w // 3),
            "Console layout moved the scene",
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--out", type=Path, default=ROOT / "build/hud")
    args = p.parse_args()
    for edition, path in MEDIA.items():
        for w, h in [(640, 480), (1280, 720), (1680, 720)]:
            out = args.out.resolve() / edition / f"{w}x{h}"
            a, b = out / "edges", out / "console"
            media = ROOT / ".local/refs" / path
            capture(args.binary, media, a, w, h)
            capture(
                args.binary, media, b, w, h, commands=["+set", "ui_consoleHUD", "1"]
            )
            compare(a, b, w, h)
            print(
                f"PASS {edition} {w}x{h} — both vials and the quicksave camera",
                flush=True,
            )


if __name__ == "__main__":
    main()
