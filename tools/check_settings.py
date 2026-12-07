"""Exercise the native Settings page through the retail menu and a new process."""

import argparse
import re
import tempfile
from pathlib import Path

from control import BINARY
from playtest import MEDIA, ROOT
from session import SCRIPTS, drive, require

# Coordinates are in the retail menu's 640 by 480 canvas. Each list advances
# one step, and each checkbox toggles. Read the engine variables back directly.
OPTIONS = {
    "r_multisamples": (280, 103, "0", "2"),
    "r_ssaa": (280, 145, "1", "1.25"),
    "r_swapInterval": (268, 169, "1", "0"),
    "joy_prompts": (268, 200, "1", "0"),
    "joy_sensitivity": (280, 246, "1", "1.25"),
    "joy_deadzone": (280, 287, "0.2", "0.25"),
    "joy_gyro": (268, 311, "0", "1"),
    "joy_gyroSensitivity": (280, 357, "1", "1.25"),
    "cg_letterbox": (268, 382, "1", "0"),
}


def readback(tick):
    return f"{tick} cmd " + ";".join(OPTIONS)


def journal(out):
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
    for label in ("cancel", "escape", "apply"):
        click(tick, 170, 416)
        tick += 31
        lines.append(f"{tick} sample {label}")
        lines.append(f"{tick + 1} capture {out}/{label}.png")
        tick += 3
        for target_x, target_y, _, _ in OPTIONS.values():
            click(tick, target_x, target_y)
            tick += 11
        lines.append(readback(tick))
        tick += 4
        if label == "escape":
            lines.extend([f"{tick} down Escape", f"{tick + 3} up Escape"])
        else:
            click(tick, 242 if label == "cancel" else 105, 416)
        tick += 32
        lines.append(readback(tick))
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
    return path, tick + 81


def verify(log, indices):
    for name, values in OPTIONS.items():
        actual = re.findall(
            rf'^"{name}" is:"([^"]+)"', log, re.MULTILINE | re.IGNORECASE
        )
        expected = [values[2 + i] for i in indices]
        require(actual == expected, f"{name} expected {expected}, got {actual}")


def test(binary, media, out, language):
    out.mkdir(parents=True, exist_ok=True)
    path, frames = journal(out)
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
        verify(log, [0, 1, 0, 1, 0, 1, 1])
        for label in ("cancel", "escape", "apply", "applied"):
            require(
                rows[label]["menu"] == "1"
                and rows[label]["time"] == rows["cancel"]["time"],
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
        verify(log, [1])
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
            )
            print(
                f"PASS {edition} {language} — {len(OPTIONS)} settings, Cancel, Escape, Apply and relaunch"
            )


if __name__ == "__main__":
    main()
