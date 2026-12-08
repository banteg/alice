"""Compare controller captions against the same frames with hints disabled."""

import argparse
import re
import tempfile
from pathlib import Path

from check_diagram import check_diagrams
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


def binding_labels(binary, media, out):
    out.mkdir(parents=True, exist_ok=True)
    script = out / "controls.txt"
    # Select Jump, enter capture mode and assign a second button.
    lines = [
        line
        for line in (SCRIPTS / "bindings.txt").read_text().splitlines()
        if line and line[0].isdigit() and int(line.split()[0]) <= 344
    ]
    # Clear the first assignment, cancel a change, then reconnect with the
    # Nintendo layout. Confirm with physical east and clear with north.
    lines += """350 pad x 1
352 pad x 0
360 sample cleared
368 pad a 1
370 pad a 0
378 pad start 1
380 pad start 0
388 sample canceled
393 pad detach
397 pad attach-nintendo
404 pad dpleft 1
406 pad dpleft 0
412 sample switched
419 pad b 1
421 pad b 0
432 pad b 1
434 pad b 0
440 sample assigned
446 pad y 1
448 pad y 0
454 pad dpdown 1
456 pad dpdown 0
462 pad y 1
464 pad y 0
470 sample split
473 cmd bind JOY14; bind JOY15; bind JOY11
480 pad detach
486 pad attach
491 cmd joy_labels 3
496 pad dpup 1
498 pad dpup 0
505 sample playstation
512 down Left Shift
514 up Left Shift
523 sample keyboard
531 pad detach""".splitlines()
    captures = (314, 327, 344, 360, 388, 412, 440, 470, 505, 523)
    lines += [f"{n} capture {out / f'{n}.png'}" for n in captures]
    lines.sort(key=lambda s: int(s.split()[0]))
    script.write_text("\n".join(lines) + "\n")
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        rows, log = drive(
            binary,
            media,
            Path(tmp),
            out,
            "controls",
            535,
            ["+map", "gvillage"],
            script=script,
            level=None,
        )
    require(all(rows[n]["menu"] == "1" for n in captures), "Lost the Controls list")

    def labels(n):
        frame = log.split(f"INPUT frame={n} capture ", 1)[1].split("INPUT frame=", 1)[0]
        return dict(
            re.findall(r"^BIND command=\[(.+?)\] label=\[(.+?)\]", frame, re.MULTILINE)
        )

    for tick, jump, attack in (
        (314, "A", "X/RT"),
        (344, "A/LB", "X/RT"),
        (360, "LB", "X/RT"),
        (388, "LB", "X/RT"),
        (412, "L", "X/ZR"),
        (440, "A/L", "X/ZR"),
        (470, "L", "X/ZR"),
        (505, "L1", "Sq/R2"),
    ):
        drawn = labels(tick)
        require(
            drawn.get("+moveup") == jump and drawn.get("+attackright") == attack,
            f"Unexpected Controls labels at {tick}: {drawn}",
        )
    require(
        labels(470).get("+movedown") == "--"
        and labels(470).get("+use") == "B"
        and {'"JOY14" = "+use"', '"JOY15" = ""', '"JOY11" = "+moveup"'}
        <= set(log.splitlines())
        and not labels(523),
        "Clearing Swim Down changed Use or the keyboard did not regain the list",
    )

    def region(tick, x, y, width, height):
        image = pixels(out / f"{tick}.png")
        return b"".join(
            image[(j * 640 + x) * 3 : (j * 640 + x + width) * 3]
            for j in range(y, y + height)
        )

    keys = {n: region(n, 211, 180, 61, 20) for n in (314, 344, 360, 388, 412, 440, 505)}
    require(
        keys[360] == keys[388]
        and len(set(keys.values())) == 6
        and region(314, 210, 442, 220, 28) != region(327, 210, 442, 220, 28),
        "The selected binding or cancel prompt did not update on screen",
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
        if edition == "win-2011":
            check_diagrams(
                args.binary,
                ROOT / ".local/refs" / MEDIA[edition],
                args.out.resolve() / edition / "diagram",
            )
        for device in ("generic", "switch"):
            layout(
                args.binary,
                ROOT / ".local/refs" / MEDIA[edition],
                args.out.resolve() / edition / device,
                device == "switch",
            )
        binding_labels(
            args.binary,
            ROOT / ".local/refs" / MEDIA[edition],
            args.out.resolve() / edition / "controls",
        )
        print(
            f"PASS {edition} Controls labels, assignment, clear and cancel across devices"
        )
        print(
            f"PASS {edition} {size} menu, stick shortcuts, input switching, unplug, opt-out, button swaps and labels"
        )


if __name__ == "__main__":
    main()
