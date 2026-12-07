"""Exercise the tower2 moving platforms and the animated camera attachment."""

import argparse
import re
import tempfile
from pathlib import Path

from control import BINARY
from playtest import MEDIA, ROOT
from session import drive, require, vector


def check_camera(log):
    probes = re.findall(
        r"^PROBE camera step=(\d+) slots=8 anchor=(.+)$", log, re.MULTILINE
    )
    require([i for i, _ in probes] == ["0", "1", "2"], "Missing camera samples")
    start = list(map(float, probes[0][1].split(",")))
    for i, anchor in probes:
        expected = [v + int(i) * d for v, d in zip(start, (10, -3, 5), strict=True)]
        require(list(map(float, anchor.split(","))) == expected, "Frozen camera anchor")


def check_platforms(rows, log):
    ids = dict(re.findall(r"^PROBE platform name=(\w+) id=(\d+)", log, re.MULTILINE))
    moves = re.findall(
        r"^PLATFORM time=\d+ name=(\w+) z=(\S+) raw=(\S+) step=(\S+)$",
        log,
        re.MULTILINE,
    )
    require(all(abs(float(step)) <= 4 for *_, step in moves), "Oversized pusher step")
    require(
        any(float(raw) > 4 and float(step) == 4 for _, _, raw, step in moves),
        "Missing spring return at the speed limit",
    )
    for i, top in enumerate((912, 1168, 1488)):
        name = f"flusher0{i + 1}"
        start = 112 + i * 66
        ride = [rows[n] for n in range(start + 1, start + 66)]
        require(
            name in ids and all(r["ground"] == ids[name] for r in ride),
            f"Lost contact with {name}",
        )
        heights = [vector(r, "origin")[2] for r in ride]
        require(
            heights == sorted(heights, reverse=True)
            and abs(heights[0] - (top + 0.025)) < 0.002
            and heights[-25:] == [top - 64 + 0.125] * 25,
            f"Incorrect travel or bounce on {name}",
        )
        require(
            any(
                part == name and float(raw) < float(step) < 0
                for part, _, raw, step in moves
            ),
            f"No partial final step on {name}",
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--out", type=Path, default=ROOT / "build/scenes")
    args = p.parse_args()
    for edition, path in MEDIA.items():
        out = args.out / edition
        out.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            profile = Path(tmp)
            script = profile / "scene.txt"
            script.write_text(
                "38 down Escape\n40 up Escape\n100 cmd test_camera\n"
                "112 cmd test_platform flusher01\n178 cmd test_platform flusher02\n"
                "244 cmd test_platform flusher03\n310 sample done\n"
            )
            rows, log = drive(
                args.binary,
                ROOT / ".local/refs" / path,
                profile,
                out,
                "tower2",
                310,
                ["+map", "tower2"],
                "tower2",
                script=script,
            )
        check_camera(log)
        check_platforms(rows, log)
        print(f"PASS {edition} camera tags at capacity and 3 tower2 platforms")


if __name__ == "__main__":
    main()
