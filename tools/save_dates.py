"""Open the real save menu with signed-boundary and unsigned retail timestamps."""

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
            f"PASS {edition} menu save/load, quick actions and six slots from 1970 through 2106"
        )


if __name__ == "__main__":
    main()
