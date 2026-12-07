"""Exercise the tower2 moving platforms and the animated camera attachment."""

import argparse
import re
import tempfile
from pathlib import Path

from control import BINARY
from playtest import MEDIA, ROOT
from session import drive, require, vector

PLATFORMS = (112, 258, 404)


def check_water(log):
    """Match each pressure switch to the completed move of the water brush."""
    before_exit = log.partition("EXIT request ")[0]
    switches = re.findall(
        r"^TRIGGER time=(\d+) entity=\d+ model=(\*\d+) thread=(MoveWater\d+)$",
        before_exit,
        re.MULTILINE,
    )
    require(
        [(model, thread) for _, model, thread in switches]
        == [("*12", "MoveWater1"), ("*10", "MoveWater2"), ("*13", "MoveWater3")],
        f"Unexpected water switch sequence: {switches}",
    )
    # maps/tower2.scr moves the water brush (origin z=-648, top z=624)
    # up 256 units in five seconds each time. Observe Mover::MoveDone
    # after a successful push, so merely starting a script cannot pass.
    stops = re.findall(
        r"^WATER time=(\d+) model=(\*\d+) z=(\S+)$", before_exit, re.MULTILINE
    )
    require(
        [(int(t), model, float(z)) for t, model, z in stops]
        == [
            (int(start) + 5000, "*11", -648 + 256 * i)
            for i, (start, _, _) in enumerate(switches, 1)
        ],
        f"Incomplete or mistimed water rises: {stops}",
    )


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
        start = PLATFORMS[i]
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
            end = PLATFORMS[-1] + 156
            script.write_text(
                "38 down Escape\n40 up Escape\n100 cmd test_camera\n"
                + "".join(
                    f"{frame} cmd test_platform flusher0{i}\n"
                    for i, frame in enumerate(PLATFORMS, 1)
                )
                + f"{end} sample done\n"
            )
            rows, log = drive(
                args.binary,
                ROOT / ".local/refs" / path,
                profile,
                out,
                "tower2",
                end,
                ["+map", "tower2"],
                "tower2",
                script=script,
            )
        check_camera(log)
        check_platforms(rows, log)
        check_water(log)
        print(f"PASS {edition} camera tags at capacity, 3 platforms and 3 water rises")


if __name__ == "__main__":
    main()
