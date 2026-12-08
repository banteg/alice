"""Exercise mouse motion, buttons, settings and focus loss through SDL."""

import argparse
import re
import tempfile
from pathlib import Path

from check_widescreen import pixels
from control import BINARY
from playtest import MEDIA, ROOT
from session import SCRIPTS, distance, drive, require, same_player, vector


def test(binary, media, out):
    with tempfile.TemporaryDirectory() as profile:
        rows, log = drive(
            binary, media, Path(profile), out, "mouse", 260, ["+map", "gvillage"]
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
    start = vector(rows["settled"], "angles")
    turned = vector(rows["turned"], "angles")
    require(
        all(abs(start[i] - turned[i]) > 0.1 for i in (0, 1)),
        "Subpixel motion failed to turn both camera axes",
    )
    same_player(rows["settled"], rows["centered"])


def options(binary, media, out):
    # Set a non-default, negative pitch after startup so the menu must
    # refresh its checkbox. The next launch must read the saved positive one.
    out.mkdir(parents=True, exist_ok=True)
    fixture = SCRIPTS / "mouse-pitch.txt"
    first = out / "initial.txt"
    first.write_text("10 cmd set m_pitch -0.035\n" + fixture.read_text())
    with tempfile.TemporaryDirectory() as tmp:
        for name, script, sign in (("initial", first, -1), ("reopen", fixture, 1)):
            rows, log = drive(
                binary,
                media,
                Path(tmp),
                out,
                name,
                680,
                ["+set", "sensitivity", "5", "+map", "gvillage"],
                script=script,
            )
            before, after = str(sign * 0.035), str(-sign * 0.035)
            old, new = str(int(sign < 0)), str(int(sign > 0))
            for cvar, expected in (
                ("m_pitch", [before] * 6 + [after] * 2),
                ("m_invert_pitch", [old, new] * 3 + [new, new]),
                ("joy_invertY", ["-1"] * 8),
            ):
                values = re.findall(rf'^"{cvar}" is:"([^"]+)"', log, re.MULTILINE)
                require(
                    values == expected,
                    f"{name} {cvar} after Back, Cancel and Apply: {values}",
                )
            center, stick, mouse = (
                vector(rows[k], "angles")[0] for k in ("centered", "tilted", "moved")
            )
            # Four ticks at 140 deg/s, 20% dead zone, then 40 mouse counts.
            delta = round((20000 - 0.2 * 32767) / 0.8) * (4 * 0.05 * 140) / 32768
            require(
                abs(center) < 0.02
                and abs(stick + sign * delta) < 0.03
                and abs(mouse - stick + sign * 7) < 0.03,
                f"{name} applied pitch: {center=}, {stick=}, {mouse=}",
            )


def pointer(binary, media, out, w, h):
    # Compare identical ticks with the pointer on two adjacent patches of
    # wall. The candle lights the menu differently on consecutive frames.
    scale = min(w / 640, h / 480)
    left = (w - min(w, 4 * h // 3)) // 2
    x, y = round(352 * scale), round(120 * scale)
    samples = ("scaled", "fixed", "dpad", "back")
    for index in (0, 1):
        run = out / f"{w}x{h}-{index}"
        run.mkdir(parents=True, exist_ok=True)
        path = run / "input.txt"
        path.write_text(
            f"""280 pad attach
298 move 8 8
299 move 0.25 -0.25
300 move 0.6 -0.6
301 move 0.15 -0.15
302 move -0.4 0.4
303 move 0.4 -0.4
304 move 0.8 -0.8
305 focus lost
306 focus gained
307 move 0.2 -0.2
308 move -0.2 0.2
310 move {x + index * round(80 * scale) - 9} {y - 7}
315 capture {run}/scaled.png
317 cmd set ui_scaleCursor 0
319 capture {run}/fixed.png
320 pad dpdown 1
322 pad dpdown 0
326 capture {run}/dpad.png
329 move 3 0
332 capture {run}/back.png
"""
        )
        for name in samples:
            (run / f"{name}.png").unlink(missing_ok=True)
        with tempfile.TemporaryDirectory(dir=run) as profile:
            rows, _ = drive(
                binary,
                media,
                Path(profile),
                run,
                "cursor",
                340,
                ["+set", "joy_prompts", "0"],
                level=None,
                script=path,
                size=f"{w}x{h}",
            )
        require(
            rows[300]["cursor"] == "8,8"
            and all(rows[i]["cursor"] == "9,7" for i in range(302, 310)),
            "Menu lost fractional motion or leaked a partial step across focus",
        )
        require(
            rows[315]["cursor"] == rows[319]["cursor"] == rows[326]["cursor"],
            "Cursor scaling or D-pad navigation moved the pointer",
        )
    for name in samples:
        a, b = (pixels(out / f"{w}x{h}-{idx}" / f"{name}.png") for idx in (0, 1))
        changed = []
        for dy in range(-3, round(36 * scale) + 4):
            for dx in range(-3, round(25 * scale) + 6):
                k = 3 * ((y + dy) * w + left + x + dx)
                if a[k : k + 3] != b[k : k + 3]:
                    changed.append((dx, dy))
        if name == "dpad":
            require(not changed, "Pointer still visible during D-pad navigation")
            continue
        require(changed, f"Missing {name} pointer")
        xs, ys = zip(*changed)
        factor = scale if name == "scaled" else 1
        # The 16 by 32 retail arrow has seven transparent rows at its base.
        require(
            min(xs) == (3 if name == "back" else 0)
            and min(ys) == 0
            and max(xs) - min(xs) + 1 == int(16 * factor)
            and abs(max(ys) + 1 - 25 * factor) <= 1,
            f"Wrong pointer bounds in {name} at {w} by {h}",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=BINARY)
    parser.add_argument("--out", type=Path, default=ROOT / "build/mouse")
    args = parser.parse_args()
    for edition, path in MEDIA.items():
        media, out = ROOT / ".local/refs" / path, args.out.resolve() / edition
        test(args.binary, media, out)
        options(args.binary, media, out / "pitch")
        for w, h in ((640, 480), (1280, 720), (1366, 768), (1920, 1080)):
            pointer(args.binary, media, out, w, h)
        print(
            f"PASS {edition} fractional motion, wheel, side buttons, focus, pitch, cursor scaling and D-pad navigation"
        )


if __name__ == "__main__":
    main()
