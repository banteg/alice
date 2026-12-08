"""Compare controller captions against the same frames with hints disabled."""

import argparse
import tempfile
from pathlib import Path

from check_widescreen import pixels
from control import BINARY
from playtest import MEDIA, ROOT
from session import SCRIPTS, drive, require

# Retain both clean and captioned captures. Changes must stay inside a small
# bottom-center rectangle even when the menu occupies only part of a display.
VISIBLE = {340, 410, 630, 650, 691, 716, 735}
CLEAN = {300, 305, 450, 565, 620, 707, 725, 745, 767}


def render(binary, media, out, size, enabled):
    out.mkdir(exist_ok=True, parents=True)
    script = out / "prompts.txt"
    lines = [
        line
        for line in (SCRIPTS / "controller.txt").read_text().splitlines()
        if line and line[0].isdigit() and int(line.split()[0]) <= 620
    ]
    # Idle stick noise shouldn't switch prompts on. Press each stick, pause,
    # change input device twice, then unplug while the menu is still open.
    lines += """302 pad leftx 1000
310 pad leftx 0
621 pad leftstick 1
639 pad leftstick 0
644 pad rightstick 1
664 pad rightstick 0
670 pad start 1
673 pad start 0
696 move 12 0
710 pad dpdown 1
712 pad dpdown 0
718 down Left Shift
721 up Left Shift
728 pad dpup 1
731 pad dpup 0
739 pad detach
750 down Escape
753 up Escape""".splitlines()
    for n in sorted(VISIBLE | CLEAN):
        lines.append(f"{n} capture {out / f'{n}.png'}")
    lines.sort(key=lambda line: int(line.split()[0]))
    script.write_text("\n".join(lines) + "\n")
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        rows, log = drive(
            binary,
            media,
            Path(tmp),
            out,
            "prompts",
            790,
            [
                "+set",
                "sensitivity",
                "5",
                "+set",
                "r_ignoreGLErrors",
                "0",
                "+set",
                "joy_prompts",
                str(int(enabled)),
            ],
            script=script,
            size=size,
        )
        require(
            rows[691]["menu"] == rows[745]["menu"] == "1" and rows[767]["menu"] == "0",
            "Expected pause, detach and resume",
        )
        require("Can't find gfx/fonts/verdana-12" not in log, "Missing caption font")


def compare(binary, media, out, size):
    for enabled in (False, True):
        render(binary, media, out / ("on" if enabled else "off"), size, enabled)
    width, height = map(int, size.split("x"))
    for n in sorted(VISIBLE | CLEAN):
        on, off = [pixels(out / state / f"{n}.png") for state in ("on", "off")]
        if n in CLEAN:
            require(on == off, f"Unexpected prompt on frame {n}")
            continue
        top, bottom = height * 440 // 480, height * 472 // 480
        start, end = width * 3 * top, width * 3 * bottom
        require(
            on[:start] == off[:start] and on[end:] == off[end:],
            f"Prompt spilled vertically on frame {n}",
        )
        # Count the light text separately from the dark strip. Missing font
        # textures leave solid dark rectangles instead of lettering.
        margin = width // 2 - height // 3
        bright = 0
        for y in range(top, bottom):
            row = y * width * 3
            left, right = row + 3 * margin, row + 3 * (width - margin)
            require(
                on[row:left] == off[row:left]
                and on[right : row + 3 * width] == off[right : row + 3 * width],
                f"Prompt too wide on frame {n}",
            )
            bright += sum(
                on[i] > 200
                and on[i + 1] > 185
                and on[i + 2] > 140
                and on[i : i + 3] != off[i : i + 3]
                for i in range(left, right, 3)
            )
        require(bright >= 30, f"Unreadable text on frame {n}: {bright} light pixels")


def layout(binary, media, out, switch):
    out.mkdir(parents=True, exist_ok=True)
    script = out / "layout.txt"
    script.write_text(
        (SCRIPTS / "controller-layout.txt")
        .read_text()
        .replace("@OUT@", str(out))
        .replace("@DEVICE@", "attach-nintendo" if switch else "attach")
        .replace("@SWAP@", "-1" if switch else "1")
    )
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        rows, log = drive(
            binary,
            media,
            Path(tmp),
            out,
            "layout",
            336,
            ["+map", "gvillage"],
            script=script,
        )
    require(
        rows["generic"]["ground"] == "1023",
        "Automatic layout failed to follow the replacement gamepad",
    )
    require(
        rows["paused"]["menu"] == "1"
        and rows["resumed"]["menu"] == "0"
        and rows["jump"]["ground"] == "1023"
        and rows["still"]["ground"] == "1022",
        "Swapped back and jump buttons did not work",
    )
    # Bind the upper two face buttons to opposite movement directions. Release
    # the second after changing the layout while the button is still held.
    first, last = log.split("INPUT frame=262 pad y 1")
    require(
        "move=127,0,0" in first.split("INPUT frame=248 pad x 1")[1]
        and "move=-127,0,0" in last
        and "move=-127,0,0" not in last.split("INPUT frame=284 sample still")[1],
        "Swapped movement buttons did not press and release correctly",
    )

    def keys(label):
        # Sample only the opaque brass keycaps. The retail pause menu keeps
        # animating behind the translucent strip between captures.
        data = pixels(out / f"{label}.png")
        return tuple(
            b"".join(
                data[(640 * y + x) * 3 : (640 * y + x + 14) * 3]
                for y in range(449, 463)
            )
            for x in (253, 334)
        )

    auto, nintendo, ps = keys("auto"), keys("nintendo"), keys("ps")
    require(
        auto == keys("xbox") == keys("both")
        and keys("physical") == (nintendo if switch else auto)
        and nintendo == keys("swap")
        and auto[1] == nintendo[0]
        and ps == keys("psswap")[::-1]
        and len(set(auto + ps)) == 4,
        "Controller label overrides did not follow the confirm/back layout",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--edition", choices=MEDIA)
    p.add_argument("--out", type=Path, default=ROOT / "build/controller-prompts")
    args = p.parse_args()
    for edition in [args.edition] if args.edition else MEDIA:
        size = "1280x720" if edition == "win-2011" else "640x480"
        compare(
            args.binary,
            ROOT / ".local/refs" / MEDIA[edition],
            args.out.resolve() / edition,
            size,
        )
        for device in ("generic", "switch"):
            layout(
                args.binary,
                ROOT / ".local/refs" / MEDIA[edition],
                args.out.resolve() / edition / device,
                device == "switch",
            )
        print(
            f"PASS {edition} {size} menu, stick shortcuts, input switching, unplug, opt-out, button swaps and labels"
        )


if __name__ == "__main__":
    main()
