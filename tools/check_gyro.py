"""Calibrate SDL motion from the Gamepad page, then change pads and relaunch."""

import argparse
import math
import re
import tempfile
from pathlib import Path

from control import BINARY
from playtest import MEDIA, ROOT
from session import SCRIPTS, drive, require, vector


def readings(start, end, pitch=0.05, yaw=-0.04, noise=0.0002):
    # The static bias is above the aiming dead zone on both axes.
    return [
        f"{tick} pad gyro {pitch + (-1) ** tick * noise:.5f} {yaw} 0.01"
        for tick in range(start, end)
    ]


def turn(rows, start, end, pitch=0, yaw=0, seconds=1):
    before, after = (vector(rows[label], "angles") for label in (start, end))
    for i, rate in enumerate((-pitch, yaw)):
        change = after[i] - before[i]
        expected = math.degrees(rate * seconds)
        require(
            abs(change - expected) < 0.03,
            f"{start} to {end} axis {i} turned {change}, expected {expected}",
        )


def test(binary, media, profile, out):
    out.mkdir(parents=True, exist_ok=True)

    def run(name, lines, frames, *args):
        path = out / f"{name}.txt"
        lines.sort(key=lambda line: int(line.split()[0]))
        path.write_text("\n".join(lines) + "\n")
        return drive(
            binary,
            media,
            profile,
            out,
            name,
            frames,
            [*args, "+map", "gvillage"],
            script=path,
        )

    # Calibrating a disabled gyro should not turn on aiming. The button takes
    # effect immediately and has its own transient feedback, even with hints off.
    pause = [
        line
        for line in (SCRIPTS / "display.txt").read_text().splitlines()
        if line[:1].isdigit() and int(line.split()[0]) <= 138
    ]
    rows, log = run(
        "menu",
        pause
        + [
            "1 pad attach",
            "164 move 106 231",
            "167 press 1",
            "170 release 1",
            "200 move -67 -58",
            "203 press 1",
            "206 release 1",
            f"228 capture {out}/still.png",
            f"276 capture {out}/calibrated.png",
            "280 down Escape",
            "283 up Escape",
            "320 down Escape",
            "323 up Escape",
            "352 down Escape",
            "355 up Escape",
            "380 sample disabled",
            "400 sample resumed",
            "401 cmd set joy_gyro 1",
            "420 sample before",
            "440 sample after",
            "464 sample motion",
            "487 sample stopped",
            "510 sample idle",
            "515 pad detach",
        ]
        + readings(205, 267)
        + readings(375, 400, 0.3, -0.35)
        + readings(405, 441)
        + readings(441, 465, 0.3, -0.35),
        519,
        "+set",
        "joy_prompts",
        "0",
    )
    require(
        "Gyro: Set the controller down" in log
        and "Gyro: Calibrated" in log
        and rows[228]["menu"] == rows[276]["menu"] == "1"
        and rows["disabled"]["menu"] == "0",
        "Menu calibration failed",
    )
    turn(rows, "disabled", "resumed")
    turn(rows, "before", "after")
    turn(rows, 444, "motion", 0.25, -0.31)
    turn(rows, "stopped", "idle")
    cfg = profile / "base/config.cfg"
    saved = re.search(
        r'^seta joy_gyroBias0 "([a-f0-9]{40} [^"]+)"',
        cfg.read_text(errors="replace"),
        re.MULTILINE,
    )
    require(
        saved and saved[1].endswith(" 0.0500000 -0.0400000 0.0100000"),
        "Wrong stored offsets",
    )

    # Leave all devices disconnected during an unrelated settings write.
    skip = ["58 down Escape", "61 up Escape"]
    run("absent", skip + ["90 cmd set joy_prompts 1"], 119)
    require(saved[1] in cfg.read_text(errors="replace"), "Lost calibration with no pad")

    rows, log = run(
        "devices",
        skip
        + [
            "1 pad attach-other",
            "96 sample other",
            "116 sample moving",
            "121 pad detach",
            "124 pad attach",
            "146 sample cold",
            "176 sample restored",
            "182 cmd joy_calibrate",
            "253 cmd joy_calibrate",
            "325 cmd joy_calibrate",
            "350 pad detach",
            "355 pad attach-basic",
            "361 cmd joy_calibrate",
            "368 pad detach",
            "377 cmd joy_calibrate",
            "380 pad attach",
            "395 sample before",
            "415 sample after",
            "422 pad detach",
        ]
        + readings(82, 119)
        + readings(148, 182)
        + readings(185, 247, noise=0.04)
        + readings(254, 275)
        + readings(327, 350)
        + readings(384, 422),
        431,
    )
    require(
        re.findall(r"^Gyro: (.*)$", log, re.MULTILINE)
        == [
            "Restored calibration",
            "Set the controller down",
            "Movement detected",
            "Set the controller down",
            "Calibration interrupted",
            "Set the controller down",
            "Calibration interrupted",
            "No gyroscope",
            "No gyroscope",
            "Restored calibration",
        ],
        "Incorrect calibration during hotplug, movement or sensor loss",
    )
    turn(rows, "other", "moving", 0.05, -0.04)
    turn(rows, 130, "cold")
    turn(rows, "cold", "restored")
    turn(rows, "before", "after")
    require(
        saved[1] in cfg.read_text(errors="replace"),
        "Interrupted calibration replaced good data",
    )

    rows, log = run(
        "temporary",
        skip
        + ["1 pad attach", "125 cmd joy_calibrate"]
        + readings(87, 125)
        + readings(127, 220, -0.04, 0.08),
        223,
        "+set",
        "joy_gyroPersist",
        "0",
    )
    turn(rows, 95, 115, 0.05, -0.04)
    turn(rows, 195, 215)
    require(
        "Gyro: Restored calibration" not in log
        and "Gyro: Calibrated" in log
        and saved[1] in cfg.read_text(errors="replace"),
        "Session-only calibration leaked to disk",
    )

    rows, log = run(
        "clear",
        skip + ["1 pad attach", "123 cmd joy_clearCalibration"] + readings(83, 158),
        163,
        "+set",
        "joy_gyroPersist",
        "1",
    )
    turn(rows, 95, 115)
    turn(rows, 131, 151, 0.05, -0.04)
    require(
        "Gyro: Calibration cleared" in log
        and saved[1] not in cfg.read_text(errors="replace"),
        "Clear did not remove this device's calibration",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=BINARY)
    parser.add_argument("--out", type=Path, default=ROOT / "build/gyro")
    args = parser.parse_args()
    for edition, path in MEDIA.items():
        out = args.out.resolve() / edition
        out.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out) as profile:
            test(args.binary, ROOT / ".local/refs" / path, Path(profile), out)
        print(
            f"PASS {edition} gyro calibration, motion, disconnects, device identity, opt-out and reset"
        )


if __name__ == "__main__":
    main()
