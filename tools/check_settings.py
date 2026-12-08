"""Exercise the native Settings pages through the retail menu and a new process."""

import argparse
import re
import tempfile
from pathlib import Path

from control import BINARY
from playtest import MEDIA, ROOT
from session import SCRIPTS, drive, require

# Coordinates are in the retail menu's 640 by 480 canvas. Each list advances
# one step, and each checkbox toggles. Read the engine variables back directly.
ADVANCED = {
    "r_multisamples": (280, 103, "0", "2"),
    "r_ssaa": (280, 144, "1", "1.25"),
    "com_maxfps": (280, 185, "85", "90"),
    "cg_camerascale": (280, 226, "0.2", "0.315"),
    "r_swapInterval": (268, 251, "1", "0"),
    "cg_letterbox": (268, 277, "1", "0"),
    "ui_consoleHUD": (268, 303, "0", "1"),
    "ui_originalIntro": (268, 329, "0", "1"),
    "ui_consoleTitle": (268, 355, "0", "1"),
    "ui_scaleCursor": (268, 381, "1", "0"),
}
GAMEPAD = {
    "joy_prompts": (268, 81, "1", "0"),
    "joy_labels": (280, 121, "0", "1"),
    "joy_swapButtons": (280, 159, "-1", "0"),
    "joy_sensitivity": (280, 197, "1", "1.25"),
    "joy_invertY": (280, 235, "-1", "0"),
    "joy_deadzone": (280, 273, "0.2", "0.25"),
    "joy_gyro": (268, 292, "0", "1"),
    "joy_gyroSensitivity": (280, 332, "1", "1.25"),
}
OPTIONS = ADVANCED | GAMEPAD


def readback(tick):
    return f"{tick} cmd " + ";".join(OPTIONS)


def journal(out, console_art):
    # Pause the village and enter Settings with the same clicks as Video.
    lines = [
        line
        for line in (SCRIPTS / "display.txt").read_text().splitlines()
        if line[:1].isdigit() and int(line.split()[0]) <= 138
    ]
    x, y = 136, 185

    def click(tick, target_x, target_y):
        nonlocal x, y
        lines.extend(
            [
                f"{tick} move {target_x - x} {target_y - y}",
                f"{tick + 3} press 1",
                f"{tick + 6} release 1",
            ]
        )
        x, y = target_x, target_y

    lines.extend([f"160 capture {out}/settings.png", readback(161)])
    tick = 164
    # Probe all variables at each step to catch changes to the inactive page.
    # The 2000 disc lacks the title art. Click its empty row to verify that
    # the unavailable control cannot change the setting.
    applied = set()
    expected = [set()]
    for page, button, controls in (
        ("advanced", 109, ADVANCED),
        ("gamepad", 242, GAMEPAD),
    ):
        for action in ("cancel", "escape", "apply"):
            label = f"{page}-{action}"
            click(tick, button, 416)
            tick += 31
            lines.append(f"{tick} sample {label}")
            lines.append(f"{tick + 1} capture {out}/{label}.png")
            tick += 3
            for target_x, target_y, _, _ in controls.values():
                click(tick, target_x, target_y)
                tick += 11
            lines.append(readback(tick))
            changed = applied.union(controls)
            if not console_art:
                changed.discard("ui_consoleTitle")
            expected.append(changed)
            tick += 4
            if action == "escape":
                lines.extend([f"{tick} down Escape", f"{tick + 3} up Escape"])
            else:
                click(tick, 242 if action == "cancel" else 105, 416)
            if action == "apply":
                applied = changed
            tick += 32
            lines.append(readback(tick))
            expected.append(applied)
            tick += 4
    lines.extend(
        [
            f"{tick} sample applied",
            f"{tick + 2} down Escape",
            f"{tick + 5} up Escape",
            f"{tick + 44} down Escape",
            f"{tick + 47} up Escape",
            f"{tick + 74} sample resumed",
        ]
    )
    path = out / "advanced.txt"
    path.write_text("\n".join(lines) + "\n")
    return path, tick + 81, expected


def verify(log, states):
    for name, values in OPTIONS.items():
        actual = re.findall(
            rf'^"{name}" is:"([^"]+)"', log, re.MULTILINE | re.IGNORECASE
        )
        expected = [values[2 + (name in changed)] for changed in states]
        require(actual == expected, f"{name} expected {expected}, got {actual}")


def test(binary, media, out, language, console_art):
    out.mkdir(parents=True, exist_ok=True)
    path, frames, expected = journal(out, console_art)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        profile = Path(tmp)
        rows, log = drive(
            binary,
            media,
            profile,
            out,
            "advanced",
            frames,
            ["+map", "gvillage"],
            script=path,
            language=language,
            audio=True,
        )
        verify(log, expected)
        for label in [
            f"{page}-{action}"
            for page in ("advanced", "gamepad")
            for action in ("cancel", "escape", "apply")
        ] + ["applied"]:
            require(
                rows[label]["menu"] == "1"
                and rows[label]["time"] == rows["advanced-cancel"]["time"],
                f"Lost pause state at {label}",
            )
        require(
            rows["resumed"]["menu"] == "0"
            and int(rows["resumed"]["time"]) > int(rows["applied"]["time"]),
            "Did not resume",
        )
        path = out / "relaunch.txt"
        path.write_text(readback(57) + "\n")
        _, log = drive(
            binary,
            media,
            profile,
            out,
            "relaunch",
            90,
            ["+map", "gvillage"],
            script=path,
            language=language,
        )
        verify(log, expected[-1:])
        require(
            "Antialiasing: 800x600 with 2 samples for 640x480" in log,
            "Missing applied scene targets on relaunch",
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--out", type=Path, default=ROOT / "build/settings")
    args = p.parse_args()
    for edition, path in MEDIA.items():
        for language in ["en", "de", "fr", "es"] if edition == "win-2011" else ["en"]:
            test(
                args.binary,
                ROOT / ".local/refs" / path,
                args.out.resolve() / edition / language,
                language,
                edition == "win-2011",
            )
            visible = len(OPTIONS) - (edition == "disc-2000")
            print(
                f"PASS {edition} {language} — {visible} settings on both pages, Cancel, Escape, Apply and relaunch"
            )


if __name__ == "__main__":
    main()
