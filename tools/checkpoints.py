"""Check native saves on retail maps, including a fresh process per restore."""

import argparse
import csv
import struct
import subprocess
import tempfile
from pathlib import Path

from playtest import MAPS, MEDIA, ROOT
from session import SCRIPTS, archive_sample, drive, require, save_header

FIELDS = [
    "edition",
    "map",
    "slot",
    "saved_ms",
    "restored_ms",
    "health",
    "origin",
    "cinematic",
]


def exercise(binary, edition, name, out):
    folder = out / edition / name
    folder.mkdir(parents=True, exist_ok=True)
    media = ROOT / ".local/refs" / MEDIA[edition]
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        profile = Path(tmp)
        before, recording = drive(
            binary,
            media,
            profile,
            folder,
            "save",
            120,
            ["+map", name],
            name,
            script=SCRIPTS / "checkpoint.txt",
            audio=True,
        )
        slot = "quicksave"
        savedir = profile / "base/save"
        saved, level, _ = save_header(profile, slot)
        require(level == name, "Wrong save map")
        require(
            int(before["before"]["time"]) <= saved <= int(before["after"]["time"]),
            "Wrong save time",
        )
        require(
            (savedir / f"{slot}.sav").stat().st_size > 0
            and (savedir / f"{slot}.tga").stat().st_size > 18,
            "Missing archive or preview",
        )
        after, log = drive(
            binary,
            media,
            profile,
            folder,
            "restore",
            120,
            ["+loadgame", slot],
            name,
            script=False,
            audio=True,
        )
        require(f"Loading game...{slot}" in log, "Engine did not open slot")
        written = archive_sample(recording, "write", slot)
        require(int(written["time"]) == saved, "Archive time differs from the header")
        require(
            written == archive_sample(log, "read", slot),
            "Restored player state changed",
        )
        restored = int(after[120]["time"])
        require(
            saved < int(after[60]["time"]) < restored
            and restored > int(before[120]["time"]),
            "Server did not continue from the save",
        )
        return [
            edition,
            name,
            slot,
            saved,
            restored,
            *(after[120][k] for k in ("health", "origin", "cinematic")),
        ]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("maps", nargs="*")
    p.add_argument("--edition", choices=MEDIA)
    p.add_argument("--binary", type=Path, default=ROOT / "build/port/alice")
    p.add_argument("--out", type=Path, default=ROOT / "build/checkpoints")
    args = p.parse_args()
    names = args.maps or MAPS
    if set(names) - set(MAPS) or len(set(names)) != len(names):
        p.error("Unknown or duplicated map")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    passed = failed = 0
    with (out / "results.tsv").open("w", newline="") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(FIELDS)
        for name in names:
            for edition in [args.edition] if args.edition else MEDIA:
                try:
                    row = exercise(args.binary.resolve(), edition, name, out)
                except (
                    ValueError,
                    OSError,
                    subprocess.SubprocessError,
                    struct.error,
                ) as error:
                    failed += 1
                    print(f"FAIL {edition} {name} {error}", flush=True)
                else:
                    writer.writerow(row)
                    f.flush()
                    passed += 1
                    print("PASS", *row, flush=True)
    print(f"{passed} restored, {failed} failed")
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
