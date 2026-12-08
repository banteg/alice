"""Exercise the retail save menu with mouse, gamepads and unsigned timestamps."""

import argparse
import re
import struct
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from control import BINARY
from playtest import MEDIA, ROOT
from session import (
    archive_sample,
    distance,
    drive,
    require,
    same_player,
    save_files,
    save_header,
)

# The filename order deliberately disagrees with chronological order.
SLOTS = {
    "jan40": 2208988800,
    "after0001": 0x80000000,
    "epoch": 0,
    "last": 0xFFFFFFFF,
    "after0000": 0x80000000,
    "before": 0x7FFFFFFF,
}


def check(log):
    visible = re.findall(
        r"^SAVE_DATE index=(\d+) slot=(\w+) utc=(.+)$", log, re.MULTILINE
    )
    require(visible, "The load/save menu did not show a date")
    require(
        visible[0][:2] == (str(len(SLOTS)), "last"), f"Wrong newest save: {visible[0]}"
    )
    selected = {}
    for index, slot, date in visible:
        selected[int(index)] = slot, " ".join(date.split())
    expected = {
        i: (
            name,
            " ".join(datetime.fromtimestamp(t, UTC).strftime("%a %b %e %T %Y").split()),
        )
        for i, (name, t) in enumerate(
            sorted(SLOTS.items(), key=lambda item: (item[1], item[0])), 1
        )
    }
    require(selected == expected, f"Wrong order or date: {selected} vs {expected}")


def round_trip(binary, media, profile, out):
    # The opening autosave occupies slot zero. Click Save, walk away,
    # then reopen the menu and click Load without changing the selection.
    rows, log = drive(
        binary, media, profile, out, "save-menu", 330, ["+map", "gvillage"]
    )
    slot = "gvillage0001"
    save_files(profile, slot)
    saved, level, _ = save_header(profile, slot)
    require(level == "gvillage", "Save button wrote the wrong map")
    for action in ("write", "read"):
        archive = archive_sample(log, action, slot)
        require(int(archive["time"]) == saved, f"Wrong {action} time for {slot}")
    require(rows["selected"]["menu"] == "1", "Load menu did not open")
    require(distance(rows["saved"], rows["changed"]) > 100, "Did not leave save point")
    require(rows["restored"]["menu"] == "0", "Load button did not return to play")
    same_player(rows["before"], rows["restored"])


def quick_actions(binary, media, profile, out):
    rows, log = drive(
        binary, media, profile, out, "save-transition", 290, ["+map", "gvillage"]
    )
    # A double load could restore the right position but lose the pause state.
    saved = archive_sample(log, "write", "quicksave")
    require(archive_sample(log, "read", "quicksave") == saved, "Changed quicksave")
    require(
        log.index("ARCHIVE read slot=quicksave ") > log.index("INPUT frame=230 down F1")
        and rows["paused"]["menu"] == "1"
        and rows["resumed"]["menu"] == "0"
        and distance(rows["original"], rows["away"]) > 100,
        "A quick action interrupted the menu animation",
    )
    same_player(rows["away"], rows["resumed"])
    same_player(rows["original"], rows["restored"])


def controller_grid(binary, media, profile, out):
    # Add seven manual saves to the opening autosave. Turn a little after
    # each one so mistakenly loading a neighbouring slot changes the view.
    lines = [
        "30 pad attach",
        "58 pad start 1",
        "61 pad start 0",
        "85 pad lefty -28000",
        "98 pad lefty 0",
    ]

    def tap(tick, button):
        lines.extend([f"{tick} pad {button} 1", f"{tick + 2} pad {button} 0"])

    confirm, save = "a", "x"
    for i in range(1, 9):
        t = 125 + 110 * (i - 1)
        if i == 5:
            lines.extend([f"{t - 10} pad detach", f"{t - 6} pad attach-nintendo"])
            confirm, save = "b", "y"
        lines.append(f"{t} sample before{i}")
        tap(t + 2, "start")
        if i == 1:
            tap(t + 34, "dpdown")  # Pause remembers Load/Save on later visits.
        tap(t + 43, confirm)
        if i == 8:
            break
        if i in (1, 7):
            lines.append(f"{t + 72} capture {out}/write-{i}.png")
        tap(t + 77, save)
        lines.extend(
            [
                f"{t + 81} sample after{i}",
                f"{t + 91} pad rightx 13500",
                f"{t + 95} pad rightx 0",
            ]
        )

    # The second page has just two entries. Cross both ways, wrap from
    # the top to the bottom of page one, then return to the first manual save.
    t += 77
    for button in (
        "leftshoulder",
        "rightshoulder",
        "leftshoulder",
        "dpup",
        "dpleft",
        "dpup",
        "dpright",
        "dpup",
        confirm,
    ):
        tap(t, button)
        t += 8
    lines.extend([f"{t + 35} sample restored", f"{t + 42} pad detach"])
    script = out / "grid.txt"
    script.write_text("\n".join(lines) + "\n")
    rows, log = drive(
        binary, media, profile, out, "grid", t + 48, ["+map", "gvillage"], script=script
    )
    for i in range(1, 8):
        slot = f"gvillage{i:04}"
        save_files(profile, slot)
        require(
            rows[f"after{i}"]["menu"] == "0"
            and rows[f"before{i}"]["angles"] != rows[f"before{i + 1}"]["angles"],
            f"Save {i} did not return to gameplay",
        )
    indices = re.findall(r"^SAVE_DATE index=(\d+)", log, re.MULTILINE)
    require(
        list(map(int, indices[-9:])) == [8, 2, 8, 2, 6, 5, 3, 4, 2],
        f"Wrong page or slot: {indices}",
    )
    first = "gvillage0001"
    saved = archive_sample(log, "write", first)
    require(archive_sample(log, "read", first) == saved, "Changed archive in Pause")
    same_player(rows["before1"], rows["restored"])

    # A fresh process can browse and load. The save shortcut has no effect
    # outside gameplay, even on a pad with the face buttons swapped.
    lines = ["250 pad attach-nintendo"]
    tap(305, "dpdown")
    tap(314, confirm)
    lines.append(f"349 capture {out}/browse.png")
    tap(360, save)
    tap(370, "leftshoulder")
    tap(383, confirm)
    lines.append("441 sample reopened")
    script = out / "browse.txt"
    script.write_text("\n".join(lines) + "\n")
    reopened, log = drive(binary, media, profile, out, "reopen", 448, [], script=script)
    require(
        "ARCHIVE write" not in log
        and "You must be in a game to save" not in log
        and archive_sample(log, "read", first) == saved,
        "Title menu attempted a save or loaded the wrong slot",
    )
    same_player(rows["before1"], reopened["reopened"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--out", type=Path, default=ROOT / "build/save-dates")
    args = p.parse_args()
    for edition, path in MEDIA.items():
        out = args.out / edition
        out.mkdir(parents=True, exist_ok=True)
        media = ROOT / ".local/refs" / path
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            round_trip(args.binary, media, Path(tmp), out)
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            quick_actions(args.binary, media, Path(tmp), out)
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            controller_grid(args.binary, media, Path(tmp), out.resolve())
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            profile = Path(tmp)
            saves = profile / "base/save"
            saves.mkdir(parents=True)
            (saves / "incomplete.ssv").write_bytes(b"incomplete")
            # Only the menu reads these headers. No scripted world data is needed.
            for name, t in SLOTS.items():
                (saves / f"{name}.ssv").write_bytes(
                    struct.pack(
                        "<Ii64s64s64s", t, 1234, b"Test", b"gvillage", name.encode()
                    )
                )
            script = profile / "dates.txt"
            script.write_text(
                "90 cmd pushmenu loadsave\n"
                + "".join(
                    f"{110 + 5 * i} cmd widgetcommand LoadSaveList selecttab {i}\n"
                    for i in range(1, len(SLOTS) + 1)
                )
                + "145 cmd popmenu 0\n170 sample done\n"
            )
            _, log = drive(
                args.binary,
                media,
                profile,
                out,
                "dates",
                170,
                ["+map", "gvillage"],
                script=script,
            )
        check(log)
        print(
            f"PASS {edition} menu save/load, two gamepad pages, quick actions and dates from 1970 through 2106"
        )


if __name__ == "__main__":
    main()
