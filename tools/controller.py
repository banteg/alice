"""Play the original menus and village with an SDL virtual gamepad."""

import argparse
import math
import re
import tempfile
from pathlib import Path

from control import BINARY
from playtest import MEDIA, ROOT
from session import (
    SCRIPTS,
    campaign,
    distance,
    drive,
    require,
    same_player,
    save_files,
    vector,
)


def exercise(binary, media, profile, out):
    rows, log = drive(
        binary,
        media,
        profile,
        out,
        "controller",
        1120,
        ["+set", "joy_gyro", "1", "+set", "sensitivity", "1.25"],
        audio=True,
    )
    require(
        log.count("Gamepad connected: Alice test controller") == 2
        and log.count("Gamepad disconnected") == 2
        and not re.search(r"^INPUT frame=\d+ (?!pad |sample )", log, re.MULTILINE),
        "Expected only virtual controller input and two hotplugs",
    )
    require(rows["title"]["menu"] == rows["title"]["gui"] == "1", "Missing menu")
    require(
        rows["movie"]["client"] == "9"
        and "playing opening.roq" in log
        and rows["arrival"]["cinematic"] == "1"
        and rows["still-cinematic"]["cinematic"] == "1"
        and rows["control"]["cinematic"] == "0"
        and rows["control"]["skill"] == "1",
        "Could not start and skip with the controller",
    )
    before, _, after = log.partition("INPUT frame=640 pad a 1")
    jump = r"^EFFECT sound/character/alice/jump\d*\.wav$"
    require(
        not re.search(jump, before, re.MULTILINE)
        and re.search(jump, after, re.MULTILINE),
        "Jump must play only after the scene",
    )
    require("PCM bits=16 " in log, "Expected original 16-bit effects")
    same_player(rows["control"], rows["quiet"])
    require(
        rows["airborne"]["ground"] == "1023" and rows["landed"]["ground"] == "1022",
        "Jump missed",
    )
    require(
        distance(rows["landed"], rows["moved"]) > 50
        and "move=63,0,0" in log
        and "move=127,0,0" in log,
        "Missing analog movement",
    )
    turned = vector(rows["turned"], "angles")
    aimed = vector(rows["aimed"], "angles")
    require(
        abs(turned[0] - 18.43) < 0.02
        and abs(turned[1] + 120.72) < 0.02
        and abs(vector(rows["centered"], "angles")[0]) < 0.1,
        "Mouse sensitivity changed the right stick turn, or recenter failed",
    )
    for i, rate in enumerate((-0.23, 0.5)):
        # The next published player state must include the new sensor event.
        # The same applies to stopping. Checking the total misses a stale tick.
        for name, ticks in (("gyro-first", 1), ("gyro-last", 8), ("gyro-stop", 8)):
            actual = vector(rows[name], "angles")[i] - turned[i]
            require(
                abs(actual - math.degrees(rate * ticks * 0.05)) < 0.02,
                f"Unexpected {name} axis {i} after {ticks} ticks: {actual}",
            )
        require(
            abs(aimed[i] - turned[i] - math.degrees(rate * 0.4)) < 0.1,
            "Wrong gyro integration",
        )
    require(
        rows["paused"]["menu"] == "1" and rows["resumed"]["menu"] == "0", "Pause failed"
    )
    require(
        "ARCHIVE write slot=quicksave " in log
        and "ARCHIVE read slot=quicksave " in log
        and distance(rows["saved"], rows["changed"]) > 100,
        "Missing quicksave or quickload",
    )
    save_files(profile, "quicksave")
    same_player(rows["saved"], rows["restored"])
    before, after = log.split("INPUT frame=1012 pad detach")
    require(
        "buttons=137" in before.split("INPUT frame=995 pad righttrigger")[1],
        "No trigger press",
    )
    idle = after.split("INPUT frame=1040 sample stopped")[1].split(
        "INPUT frame=1060 pad attach"
    )[0]
    commands = re.findall(
        r"^CONTROL .*?move=(\S+) .*?buttons=(\d+)", idle, re.MULTILINE
    )
    require(
        commands and set(commands) == {("0,0,0", "8")}, "Stuck controls on disconnect"
    )
    same_player(rows["stopped"], rows["still"])
    require(
        distance(rows["still"], rows["reconnected"]) > 50, "No movement after reconnect"
    )


def travel(binary, media, profile, out):
    # PM_CmdScale bases speed on the largest component. Check the actual
    # signed movement bytes delivered to the server after each angle change.
    cases = [
        (4500, -4500, 0, 0),
        (0, -19660, 63, 0),
        (13902, -13902, 63, 63),
        (0, -32768, 127, 0),
        (23170, -23170, 127, 127),
        (19661, -26214, 127, 95),
        (-26214, 19661, -95, -127),
        (-32768, 32767, -127, -127),
        (0, 0, 0, 0),
    ]
    lines = ["20 pad attach", "58 pad start 1", "60 pad start 0"]
    for i, (x, y, _, _) in enumerate(cases):
        tick = 90 + 6 * i
        lines += [f"{tick} pad leftx {x}", f"{tick} pad lefty {y}"]
    lines.append(f"{tick + 6} pad detach")
    script = out / "travel.txt"
    script.write_text("\n".join(lines) + "\n")
    _, log = drive(
        binary,
        media,
        profile,
        out,
        "travel",
        tick + 10,
        ["+map", "gvillage"],
        script=script,
    )
    for i, (x, y, forward, side) in enumerate(cases):
        tick = 90 + 6 * i
        _, found, text = log.partition(f"INPUT frame={tick} pad lefty {y}\n")
        block, end, _ = text.partition(f"INPUT frame={tick + 6} ")
        commands = re.findall(r"^CONTROL time=\d+ move=([^ ]+)", block, re.MULTILINE)
        require(
            found
            and end
            and len(commands) >= 5
            and set(commands[-4:]) == {f"{forward},{side},0"},
            f"Unexpected stick travel at {x}, {y}: {commands}",
        )


def pitch(binary, media, profile, out):
    # Exercise the sign of each input on its own, in the same session. The
    # original code inherits the mouse's pitch setting in automatic mode.
    lines = ["20 pad attach", "58 down Escape", "60 up Escape"]
    cases = []
    for mouse in (1, -1):
        for invert in (-1, 0, 1):
            tick = 90 + 48 * len(cases)
            cases.append((mouse, invert, tick))
            lines.extend(
                [
                    f"{tick} cmd set m_pitch {mouse * 0.02}; set joy_invertY {invert}",
                    f"{tick + 1} pad rightstick 1",
                    f"{tick + 3} pad rightstick 0",
                    f"{tick + 8} pad righty 20000",
                    f"{tick + 12} pad righty 0",
                    f"{tick + 20} move 0 40",
                    f"{tick + 30} pad gyro 0.25 0 0",
                    f"{tick + 34} pad gyro 0 0 0",
                ]
            )
    lines.append(f"{tick + 47} pad detach")
    script = out / "pitch.txt"
    script.write_text("\n".join(lines) + "\n")
    rows, _ = drive(
        binary,
        media,
        profile,
        out,
        "pitch",
        tick + 48,
        ["+set", "joy_gyro", "1", "+set", "sensitivity", "5", "+map", "gvillage"],
        script=script,
    )
    # 20% radial dead zone, four 50 ms ticks at the stock 140 degrees/s.
    delta = round((20000 - 0.2 * 32767) / 0.8) * (4 * 0.05 * 140) / 32768
    for mouse, invert, tick in cases:
        center, stick, pointer, sensor = (
            vector(rows[tick + dt], "angles")[0] for dt in (7, 19, 29, 44)
        )
        sign = mouse if invert < 0 else 1 - 2 * invert
        require(
            abs(center) < 0.02
            and abs(stick - sign * delta) < 0.03
            and abs(pointer - stick - mouse * 4) < 0.03
            and abs(sensor - pointer + math.degrees(0.05)) < 0.03,
            f"Pitch with m_pitch sign {mouse}, joy_invertY {invert}: "
            f"{center=}, {stick=}, {pointer=}, {sensor=}",
        )


def shortcut(binary, media, profile, out):
    # Use an existing input recording to collect the knife before assigning it.
    script = out / "shortcut.txt"
    prefix = [
        line
        for line in (SCRIPTS / "village-exit.txt").read_text().splitlines()
        if line and line[0].isdigit() and int(line.split()[0]) <= 1200
    ]
    script.write_text(
        "\n".join(prefix)
        + """
1210 pad attach
1215 pad leftstick 1
1217 pad dpright 1
1220 pad dpright 0
1223 pad leftstick 0
1230 sample bound
1240 pad detach
1245 cmd bind JOY11 +moveup; unbind JOY12
"""
    )
    r, log = drive(
        binary,
        media,
        profile,
        out,
        "shortcut",
        1260,
        [
            "+set",
            "sensitivity",
            "5",
            "+set",
            "m_yaw",
            "0.02",
            "+set",
            "s_loadas8bit",
            "1",
        ],
        script=script,
        audio=True,
    )
    cfg = (profile / "base/config.cfg").read_text()
    require(
        "PCM bits=8 " in log and "PCM bits=16 " not in log,
        "Legacy effect conversion did not take effect",
    )
    require(
        r["bound"]["held"] == "Knife"
        and "Gamepad: JOY6 selects Knife" in log
        and 'bind JOY6 "use Knife"' in cfg,
        "Could not bind the current inventory item",
    )
    # Check the bindings after both the game config and first-device defaults
    # have had a chance to run again. The two editions print empty keys
    # differently when the retail config supplied a binding before unbindall.
    rows, log = drive(
        binary,
        media,
        profile,
        out,
        "controller-restore",
        155,
        ["+map", "gvillage"],
    )
    lines = set(log.splitlines())
    require(
        {
            '"JOY6" = "use Knife"',
            '"JOY11" = "+moveup"',
            '"JOY14" = "+UseAndDown"',
            "+UseAndDown : +use; +movedown",
            "-UseAndDown : -use; -movedown",
        }
        <= lines
        and lines & {'"JOY12" = ""', '"JOY12" is not bound'},
        "Controller shortcuts, aliases or custom bindings changed on restart",
    )
    crouch = log.split("INPUT frame=95 pad b 1")[1].split("INPUT frame=103 pad b 0")[0]
    require(
        "move=0,0,-127 " in crouch
        and "buttons=168" in crouch
        and rows["ready"]["ground"] == "1022"
        and rows["jump"]["ground"] == "1023"
        and rows["landed"]["ground"] == "1022",
        "Use/crouch or custom shoulder jump failed after restart",
    )


def bindings(binary, media, profile, out):
    rows, log = drive(
        binary, media, profile, out, "bindings", 560, ["+map", "gvillage"]
    )
    require(
        rows["ready"]["menu"] == "1" and rows["resumed"]["menu"] == "0",
        "Controls did not return to play",
    )
    for label, expected in (
        ("ready", {"SPACE", "JOY15"}),
        ("shoulder", {"SPACE", "JOY11", "JOY15"}),
        ("keyboard", {"j", "JOY11", "JOY15"}),
        ("empty", {"JOY11", "JOY15"}),
        ("restored", {"SPACE", "JOY11", "JOY15"}),
    ):
        segment = log.split(f" sample {label}\n", 1)[1].split(" sample ", 1)[0]
        actual = set(re.findall(r'^"(\w+)" = "\+moveup"$', segment, re.MULTILINE))
        require(actual == expected, f"Jump bindings after {label}: {actual}")

    rows, _ = drive(
        binary, media, profile, out, "bindings-restore", 225, ["+map", "gvillage"]
    )
    require(rows["ready"]["ground"] == "1022", "Expected to start on the ground")
    for key in ("space", "shoulder", "face"):
        require(
            rows[key]["ground"] == "1023" and rows["land-" + key]["ground"] == "1022",
            f"Could not jump and land with {key} after editing Controls",
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--edition", choices=MEDIA)
    p.add_argument("--out", type=Path, default=ROOT / "build/controller")
    args = p.parse_args()
    for edition in [args.edition] if args.edition else MEDIA:
        folder = args.out.resolve() / edition
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            media = ROOT / ".local/refs" / MEDIA[edition]
            exercise(args.binary, media, Path(tmp), folder)
            shortcut(args.binary, media, Path(tmp), folder)
            pitch(args.binary, media, Path(tmp), folder)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            travel(args.binary, media, Path(tmp), folder)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            route = campaign(args.binary, media, Path(tmp), folder, controller=True)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            bindings(args.binary, media, Path(tmp), folder)
        print(f"PASS {edition} gamepad {route}", flush=True)
        print(
            f"PASS {edition} keyboard and gamepad remapping from Controls", flush=True
        )
        print(
            f"PASS {edition} virtual gamepad, menu, sticks, independent inversion, gyro, pause, save, load, hotplug, saved shortcuts and remaps",
            flush=True,
        )


if __name__ == "__main__":
    main()
