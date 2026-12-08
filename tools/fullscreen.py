"""Visible desktop fullscreen smoke test with a disposable profile."""

import argparse
import math
import re
import struct
import subprocess
import tempfile
from pathlib import Path

from check_widescreen import crop, mean_error, pixels
from playtest import MEDIA, ROOT, check, snapshots
from session import SCRIPTS, distance, pad_focus, require
from verify_install import audit_app


def trial(binary, media, profile, out, name, frames, args, script, *, size="640x480"):
    path = out / f"{name}.txt"
    path.write_text(script)
    log = out / f"{name}.log"
    with log.open("wb") as file:
        subprocess.run(
            [
                binary,
                "--data",
                media,
                "--profile",
                profile,
                *(["--size", size] if size else []),
                "--step",
                "50",
                "--frames",
                str(frames),
                "--script",
                path,
                "--audio-dump",
                profile / "mix.wav",
                *args,
                "+set",
                "s_initsound",
                "1",
                "+set",
                "r_swapInterval",
                "0",
            ],
            stdout=file,
            stderr=subprocess.STDOUT,
            check=True,
            timeout=120,
        )
    text = log.read_text(errors="replace")
    require(
        "Cannot switch fullscreen" not in text
        and "Fullscreen startup deferred" not in text,
        f"Mode switch failed, see {log}",
    )
    require("----- CL_Shutdown" in text, f"Incomplete run, see {log}")
    return text


def display(text, states, window=(640, 480)):
    initial = re.search(r"^DISPLAY initial .* density=([0-9.]+)$", text, re.MULTILINE)
    require(initial, "Missing window pixel density")
    density = float(initial[1])
    require(0 < density <= 8, f"Invalid density {density}")
    expected = tuple(round(points * density) for points in window)
    matches = re.findall(
        r"^DISPLAY (?:initial|changed) fullscreen=(\d) size=(\d+)x(\d+)",
        text,
        re.MULTILINE,
    )
    require(
        "".join(m[0] for m in matches) == states, f"Expected {states}, got {matches}"
    )
    sizes = [(int(w), int(h)) for _, w, h in matches]
    for state, (w, h) in zip(states, sizes, strict=True):
        if state == "0":
            require(
                (w, h) == expected, f"Wrong window bounds {w}x{h}, expected {expected}"
            )
    return sizes


def verify_targets(text, sizes):
    targets = re.findall(
        r"^Antialiasing: (\d+)x(\d+) with (\d+) samples for (\d+)x(\d+)",
        text,
        re.MULTILINE,
    )
    actual = [(int(w), int(h)) for _, _, _, w, h in targets]
    require(actual == sizes, f"Scene resize history {actual}, expected {sizes}")
    for sw, sh, samples, w, h in targets:
        require(
            int(samples) >= 2 and int(sw) > int(w) and int(sh) > int(h),
            f"Missing filtering at {w}x{h}",
        )


def settings(binary, media, out, args, desktop):
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        profile = Path(tmp)
        text = trial(
            binary,
            media,
            profile,
            out,
            "settings",
            450,
            [*args, "+set", "r_mode", "0", "+map", "gvillage"],
            (SCRIPTS / "display.txt").read_text(),
        )
        check(text, "gvillage", 450)
        require(
            display(text, "01")[-1] == desktop, "Settings changed the wrong display"
        )
        require(
            text.count("RE_Shutdown(") == 1 and "Player: in_restart" not in text,
            "Applying the display options restarted the renderer or input",
        )
        r = {int(row["frame"]): row for row in snapshots(text)}
        require(
            all(
                r[n]["menu"] == "1" and r[n]["time"] == r[192]["time"]
                for n in r
                if 192 <= n <= 358
            )
            and r[437]["menu"] == "0"
            and int(r[437]["time"]) > int(r[358]["time"]),
            "Cancel or Apply advanced the paused game, or play failed to resume",
        )
        w, h = desktop
        expected = (min(w, 4 * h // 3) * 94 / 640, 415 * h / 480)
        require(
            math.dist(tuple(map(int, r[358]["cursor"].split(","))), expected) < 1.5,
            "Settings lost the cursor position",
        )
        # A different launch size used to renumber the saved presets.
        cfg = (profile / "base/config.cfg").read_text()
        require(
            'seta r_mode "2"' in cfg and 'seta r_fullscreen "1"' in cfg,
            "Lost menu choice",
        )
        text = trial(
            binary,
            media,
            profile,
            out,
            "settings-reopen",
            50,
            [],
            "20 down F11\n22 up F11\n",
            size="1280x720",
        )
        require(display(text, "10", (800, 600))[0] == desktop, "Lost display bounds")


def custom_window(binary, media, out):
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        profile = Path(tmp)
        text = trial(
            binary,
            media,
            profile,
            out,
            "custom",
            40,
            ["--windowed", "+set", "r_highDpi", "0", "+set", "r_mode", "-1"],
            "18 sample custom\n",
            size="713x481",
        )
        require(
            display(text, "0", (713, 481)) == [(713, 481)], "Failed to disable high DPI"
        )
        text = trial(
            binary,
            media,
            profile,
            out,
            "custom-reopen",
            40,
            ["+set", "r_mode", "999"],
            "18 sample custom\n",
            size=None,
        )
        require(
            display(text, "0", (713, 481)) == [(713, 481)]
            and 'seta r_mode "999"' not in (profile / "base/config.cfg").read_text(),
            "Invalid preset did not fall back to the saved custom size",
        )


BOXES = ("before", "toggled", "reopened", "repeated")


def check_checkbox(captures, size):
    """Compare the actual Fullscreen check mark across a canceled edit."""
    w, h = size
    ui = min(w, 4 * h // 3)
    left = (w - ui) // 2 + round(260 * ui / 640)
    y1, y2 = round(158 * h / 480), round(174 * h / 480)
    boxes = []
    for path in captures:
        data = pixels(path)
        require(len(data) == w * h * 3, f"Unexpected drawable size in {path}")
        boxes.append(crop(data[y1 * w * 3 : y2 * w * 3], w, left, round(16 * ui / 640)))
    a, b, c, d = boxes
    require(
        mean_error(a, b) > 1 and mean_error(a, c) < 0.25 and mean_error(b, d) < 0.25,
        "Fullscreen did not toggle, reset after Cancel and toggle again",
    )


def pad_settings(binary, media, out, options, *, dpad=False, focus=False):
    """Visit Video and toggle the desktop mode in both directions by pad alone."""
    journal = "dpad-display.txt" if dpad else "controller-display.txt"
    script = (SCRIPTS / journal).read_text()
    for line in script.splitlines():
        if line and not line.startswith("#"):
            require(line.split()[1] in ("pad", "sample"), f"Unexpected action {line}")
            if dpad and int(line.split()[0]) < 525:
                require(
                    line.split()[2] not in {"leftx", "lefty", "rightx", "righty"},
                    "Stick input during D-pad navigation",
                )
    desktop = None
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        profile = Path(tmp)
        for tag, states, window, mode in (
            ("pad-enter", "01", (640, 480), 2),
            ("pad-exit", "10", (1024, 768), 3),
        ):
            start = ["--windowed", "+set", "r_mode", "0"] if desktop is None else []
            run = script
            if dpad:
                captures = [out / f"{tag}-{name}.png" for name in BOXES]
                for name, capture in zip(BOXES, captures, strict=True):
                    capture.unlink(missing_ok=True)
                    run = run.replace(f"sample box-{name}", f"capture {capture}")
            text = trial(
                binary,
                media,
                profile,
                out,
                tag,
                585,
                [*start, *options, "+map", "gvillage"],
                run,
            )
            check(text, "gvillage", 585)
            sizes = display(text, states, window)
            if desktop is None:
                desktop = sizes[-1]
            else:
                require(sizes[0] == desktop, "Lost fullscreen bounds across relaunch")
            if options:
                verify_targets(text, sizes)
            require(
                text.count("Gamepad connected: Alice test controller") == 1
                and text.index("INPUT frame=416 pad a 1")
                < text.index("DISPLAY changed")
                and text.count("RE_Shutdown(") == 1,
                "Controller disconnected or Video changed the mode before Apply",
            )
            rows = {int(row["frame"]): row for row in snapshots(text)}
            require(
                all(
                    rows[i]["menu"] == "1" and rows[i]["time"] == rows[235]["time"]
                    for i in (235, 315, 416, 446)
                )
                and rows[525]["menu"] == rows[577]["menu"] == "0"
                and distance(rows[525], rows[577]) > 150,
                "Game advanced in Settings or left stick did not resume movement",
            )
            if dpad:
                check_checkbox(captures, sizes[0])
                require(
                    rows[235]["cursor"] == rows[315]["cursor"],
                    "D-pad moved the pointer",
                )
                if focus:
                    require(
                        all(
                            "group=group_video link=r_fullscreen " in pad_focus(text, i)
                            for i in (259, 386)
                        ),
                        "D-pad did not reach Fullscreen twice",
                    )
            else:
                w, h = sizes[-1]
                x, y = map(int, rows[446]["cursor"].split(","))
                logical = (x * 640 / min(w, 4 * h // 3), y * 480 / h)
                require(
                    math.dist(logical, (94, 415)) < 3, f"Lost pad cursor at {logical}"
                )
            cfg = (profile / "base/config.cfg").read_text()
            require(
                f'seta r_fullscreen "{states[-1]}"' in cfg
                and f'seta r_mode "{mode}"' in cfg,
                f"{tag}: lost controller display selection",
            )
    return desktop


def verify(binary, edition, out, antialias, gamepad=False, dpad=False, focus=False):
    media = ROOT / ".local/refs" / MEDIA[edition]
    out.mkdir(parents=True, exist_ok=True)
    options = []
    if antialias:
        options = [
            "+set",
            "r_multisamples",
            "4",
            "+set",
            "r_ssaa",
            "1.5",
            "+set",
            "r_ignoreGLErrors",
            "0",
        ]
    if gamepad or dpad:
        w, h = pad_settings(binary, media, out, options, dpad=dpad, focus=focus)
        device = "D-pad" if dpad else "gamepad"
        print(
            f"PASS {edition} {device}: Cancel, Apply to {w}x{h}, relaunch, windowed and walking",
            flush=True,
        )
        return
    menu = out / "menu.png"
    game = out / "game.png"
    for path in [menu, game]:
        path.unlink(missing_ok=True)
    # Enter fullscreen with the pointer on New Game. Click there without
    # another movement, then return to 640x480 for the difficulty selector.
    script = (SCRIPTS / "title.txt").read_text()
    script = script.replace(
        "350 press", f"343 down F11\n345 up F11\n348 capture {menu}\n350 press"
    )
    script = script.replace("390 move", "380 down F11\n382 up F11\n390 move")
    script = script.replace("650 down", "630 down F11\n632 up F11\n650 down")
    script += f"700 capture {game}\n"
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        profile = Path(tmp)
        args = ["--windowed", *options]
        text = trial(
            binary,
            media,
            profile,
            out,
            "toggle",
            720,
            [*args, "+set", "r_mode", "0"],
            script,
        )
        check(text, "gvillage", 720)
        sizes = display(text, "0101")
        if antialias:
            verify_targets(text, sizes)
        require(sizes[1] == sizes[3], "Fullscreen bounds changed")
        r = {int(s["frame"]): s for s in snapshots(text)}
        w, h = sizes[1]
        expected = (min(w, 4 * h // 3) / 4, 43 * h / 480)
        require(
            math.dist(tuple(map(int, r[348]["cursor"].split(","))), expected) < 1.5,
            "Cursor moved off New Game",
        )
        require(
            r[450]["client"] == "9"
            and r[620]["cinematic"] == "0"
            and distance(r[620], r[690]) > 100,
            "New Game or walk failed",
        )
        for path in [menu, game]:
            require(
                path.stat().st_size > 4096
                and struct.unpack_from(">II", path.read_bytes(), 16) == (w, h),
                f"Wrong capture {path}",
            )
        cfg = profile / "base/config.cfg"
        require(
            'seta r_fullscreen "1"' in cfg.read_text(), "Lost fullscreen preference"
        )
        text = trial(
            binary, media, profile, out, "reopen", 50, [], "20 down F11\n22 up F11\n"
        )
        require(
            display(text, "10")[0] == sizes[1], "Wrong desktop bounds after restart"
        )
        require('seta r_fullscreen "0"' in cfg.read_text(), "Lost windowed preference")
        text = trial(
            binary, media, profile, out, "window", 30, [], "20 sample window\n"
        )
        bounds = display(text, "0")
        if antialias:
            verify_targets(text, bounds)
    settings(binary, media, out, args, sizes[1])
    custom_window(binary, media, out)
    print(
        f"PASS {edition} {sizes[0][0]}x{sizes[0][1]} ↔ {w}x{h}, menu click, live movement, Settings Cancel/Apply and custom size",
        flush=True,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    builds = p.add_mutually_exclusive_group()
    builds.add_argument("--binary", type=Path, default=ROOT / "build/port/alice")
    builds.add_argument(
        "--app", type=Path, help="Verify the signed Mac app before and after play"
    )
    p.add_argument("--edition", choices=MEDIA)
    p.add_argument(
        "--gamepad",
        action="store_true",
        help="Use only a virtual SDL gamepad",
    )
    p.add_argument(
        "--focus",
        action="store_true",
        help="Also check D-pad focus records in the automation build",
    )
    p.add_argument(
        "--dpad",
        action="store_true",
        help="Navigate Settings using directional buttons without the analog pointer",
    )
    p.add_argument(
        "--antialias",
        action="store_true",
        help="Exercise MSAA and SSAA during each resize",
    )
    p.add_argument("--out", type=Path, default=ROOT / "build/fullscreen")
    args = p.parse_args()
    if args.app and args.focus:
        p.error("The signed Mac app does not report menu focus")
    binary = args.app / audit_app(args.app) if args.app else args.binary
    for edition in [args.edition] if args.edition else MEDIA:
        verify(
            binary,
            edition,
            args.out.resolve() / edition,
            args.antialias,
            args.gamepad,
            args.dpad,
            args.focus,
        )
    if args.app:
        audit_app(args.app)


if __name__ == "__main__":
    main()
