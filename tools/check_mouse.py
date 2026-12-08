"""Exercise wheel resolution, mouse buttons and focus loss through SDL."""

import argparse
import re
import tempfile
from pathlib import Path

from control import BINARY
from playtest import MEDIA, ROOT
from session import distance, drive, require, same_player, vector


def test(binary, media, out):
    with tempfile.TemporaryDirectory() as profile:
        rows, log = drive(
            binary, media, Path(profile), out, "mouse", 235, ["+map", "gvillage"]
        )

    # Inspect the output of the bindings. A wheel key that wasn't released
    # between steps would lose repeated presses on the same tick.
    actual = []
    tick = None
    for line in log.splitlines():
        if match := re.match(r"INPUT frame=(\d+) ", line):
            tick = int(match[1])
        if line.startswith(("SCROLL_", "SIDE_")):
            actual.append((tick, line.strip()))
    expected = [
        (94, "SCROLL_UP"),
        (98, "SCROLL_UP"),
        (98, "SCROLL_UP"),
        (101, "SCROLL_UP"),
        (105, "SCROLL_DOWN"),
        (105, "SCROLL_DOWN"),
        (106, "SCROLL_DOWN"),
        (109, "SCROLL_UP"),
        (109, "SIDE_BACK"),
        (109, "SCROLL_DOWN"),
        (109, "SCROLL_DOWN"),
        (109, "SIDE_FORWARD"),
        (111, "SCROLL_DOWN"),
        (182, "SCROLL_UP"),
    ]
    require(actual == expected, f"Unexpected wheel or button sequence {actual}")
    require(
        "Gyro: Calibration interrupted" in log
        and distance(rows["notches"], rows["moving"]) > 60
        and abs(vector(rows["moving"])[0] - vector(rows["notches"])[0]) > 10,
        "Did not lose focus with gyro calibration, forward and strafe active",
    )
    for tick in range(149, 189):
        same_player(rows["blur"], rows[tick])
        require(rows[tick]["menu"] == "0", "Background Start button opened a menu")
    require(
        distance(rows["engaged"], rows["released"]) > 75,
        "Mouse 4 did not resume after regaining focus",
    )
    same_player(rows["released"], rows["settled"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=BINARY)
    parser.add_argument("--out", type=Path, default=ROOT / "build/mouse")
    args = parser.parse_args()
    for edition, path in MEDIA.items():
        test(args.binary, ROOT / ".local/refs" / path, args.out.resolve() / edition)
        print(
            f"PASS {edition} fractional, reversed and combined scroll, side buttons and focus changes"
        )


if __name__ == "__main__":
    main()
