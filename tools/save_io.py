"""Compare the save writer against stdio on the same sequence of writes and seeks."""

import argparse
import re
import tempfile
import zlib
from pathlib import Path

from control import BINARY
from playtest import MEDIA, ROOT
from session import SCRIPTS, drive, require, save_files, save_header


def trial(binary, media, out, level, mode):
    commands = {
        "direct": ["+set", "test_directSave", "1"],
        "compare": ["+set", "test_compareSave", "1"],
        "buffer": [],
    }
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        profile = Path(tmp)
        _, log = drive(
            binary,
            media,
            profile,
            out,
            mode,
            120,
            [*commands[mode], "+map", level],
            level,
            script=SCRIPTS / "checkpoint.txt",
        )
        measurements = re.findall(
            r"^SAVE_IO mode=(\w+) writes=(\d+) seeks=(\d+) ns=(\d+)$",
            log,
            re.MULTILINE,
        )
        require(len(measurements) == 1, f"Missing save timing for {level}")
        path, writes, seeks, ns = measurements[0]
        require(
            path == ("direct" if mode == "direct" else "buffer"), f"Wrong writer {path}"
        )
        require(
            int(writes) > 10000 and int(seeks) > 100, "Did not exercise backpatching"
        )
        save_files(profile, "quicksave")
        if mode == "compare":
            data = (profile / "base/save/quicksave.sav").read_bytes()
            tag = f"SAVE_COMPARE size={len(data)} crc={zlib.crc32(data):08x}"
            require(tag in log, "Save on disk differs from the comparison stream")
            time, name, _ = save_header(profile, "quicksave")
            rows, restored = drive(
                binary,
                media,
                profile,
                out,
                "restore",
                120,
                ["+loadgame", "quicksave"],
                level,
                script=False,
            )
            require(
                name == level
                and "Loading game...quicksave" in restored
                and int(rows[120]["time"]) > time,
                f"Did not continue in {level}",
            )
        return int(writes), int(seeks), int(ns) / 1e6


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--out", type=Path, default=ROOT / "build/save-io")
    args = p.parse_args()
    for edition, path in MEDIA.items():
        for level in ("gvillage", "potears1", "tower2"):
            out = args.out / edition / level
            out.mkdir(parents=True, exist_ok=True)
            direct, buffered, reference = (
                trial(args.binary, ROOT / ".local/refs" / path, out, level, mode)
                for mode in ("direct", "buffer", "compare")
            )
            require(
                direct[:2] == buffered[:2] == reference[:2],
                "Different save operation counts",
            )
            print(
                f"PASS {edition} {level} {buffered[0]} writes, {buffered[1]} seeks, "
                f"{direct[2]:.1f} ms direct, {buffered[2]:.1f} ms buffered"
            )


if __name__ == "__main__":
    main()
