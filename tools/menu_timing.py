"""Check the original pause button and Settings model on two display clocks."""

import argparse
import itertools
import re
import tempfile
from pathlib import Path

from control import BINARY, events
from playtest import MEDIA, ROOT
from session import SCRIPTS, drive, require


def clicks(path, height, step):
    # Use the real New Game path. "Back to Game" only slides while alive.
    actions = [
        *events(SCRIPTS / "title.txt"),
        (720, "down Escape"),
        (723, "up Escape"),
        (750, "move -1500 -1500"),
        (760, "move 136 185"),
        (770, "press 1"),
        (773, "release 1"),
        (834, "sample settings"),
        (1020, "down Escape"),
        (1023, "up Escape"),
        (1060, "sample back"),
        (1080, "down Escape"),
        (1083, "up Escape"),
        (1120, "sample play"),
    ]
    with path.open("w") as f:
        for tick, action in actions:
            # Select medium 700 ms after opening New Game, while it fades in.
            tick = {390: 366, 420: 367, 423: 369}.get(tick, tick)
            if action.startswith("move "):
                x, y = (round(int(v) * height / 480) for v in action.split()[1:])
                action = f"move {x} {y}"
            print(round(50 * tick / step), action, file=f)


def check_motion(log, step):
    # The authored rect in ui/main.urc starts at y=455 and slides 25 units
    # in half a second. Check both directions on both visits to the menu.
    groups = []
    for t, frac, y in re.findall(
        r"^MOTION time=(\d+) dir=3 frac=([\d.]+) x=0\.000 y=([\d.]+)$",
        log,
        re.MULTILINE,
    ):
        require(abs(float(y) - (480 - 25 * float(frac))) < 0.001, "Wrong slide edge")
        if not groups or int(t) - groups[-1][-1][0] > step:
            groups.append([])
        groups[-1].append((int(t), float(y)))
    require(len(groups) == 4, "Missing pause button slide")
    for i, group in enumerate(groups):
        require(len(group) == 500 // step - 1, "Wrong slide duration")
        start, end = (480, 455) if i % 2 == 0 else (455, 480)
        for n, (_, y) in enumerate(group, start=1):
            expected = start + (end - start) * n * step / 500
            require(abs(y - expected) < 0.001, f"Unexpected button position {y}")


def check_blinks(log, step):
    samples = [
        (int(t), int(closed))
        for t, closed in re.findall(
            r"^BLINK time=(\d+) closed=([01])$", log, re.MULTILINE
        )
    ]
    require(len(samples) * step >= 11000, "Missing Settings model")
    closed_at = []
    for (t0, prev), (t, closed) in itertools.pairwise(samples):
        require(t == t0 + step, "Skipped Settings frame")
        if closed and not prev:
            closed_at.append(t)
        if prev and not closed and closed_at:
            require(abs(t - closed_at[-1] - 250) < step, "Wrong blink duration")
    require(len(closed_at) >= 2, "Missing blink cycle")
    for a, b in itertools.pairwise(closed_at):
        require(abs(b - a - 5050) < step, "Blink period changed with frame rate")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--edition", choices=MEDIA)
    p.add_argument("--out", type=Path, default=ROOT / "build/menu")
    args = p.parse_args()
    for edition in [args.edition] if args.edition else MEDIA:
        media = ROOT / ".local/refs" / MEDIA[edition]
        out = args.out.resolve() / edition
        out.mkdir(parents=True, exist_ok=True)
        for step, w, h in [(50, 640, 480), (50, 1280, 720), (20, 1280, 720)]:
            with tempfile.TemporaryDirectory(dir=out) as tmp:
                script = Path(tmp) / "clicks.txt"
                clicks(script, h, step)
                rows, log = drive(
                    args.binary,
                    media,
                    Path(tmp),
                    out,
                    f"menu-{w}x{h}-{step}",
                    57000 // step,
                    [],
                    script=script,
                    step=step,
                    size=f"{w}x{h}",
                )
            require(f" | {w}x{h}\n" in log, "Wrong drawable size")
            require(
                rows["movie"]["client"] == "9"
                and rows["movie"]["menu"] == rows["movie"]["gui"] == "0"
                and rows["control"]["skill"] == "1",
                "A fast difficulty click left a menu over the movie",
            )
            require(
                rows["settings"]["menu"] == rows["back"]["menu"] == "1"
                and rows["settings"]["time"] == rows["back"]["time"]
                and rows["play"]["menu"] == "0",
                "Settings or resume failed",
            )
            check_motion(log, step)
            check_blinks(log, step)
        print(f"PASS {edition} Settings blinks and pause transitions at 20 and 50 fps")


if __name__ == "__main__":
    main()
