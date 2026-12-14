"""Check the save writer against stdio and compare archives across processes."""

import re
import zlib
from pathlib import Path

from control import BINARY
from playtest import check_parser, editions, temporary_profile
from session import SCRIPTS, drive, require, save_files, save_header


def trial(binary, media, out, level, mode):
    commands = {
        "direct": ["+set", "test_directSave", "1"],
        "compare": ["+set", "test_compareSave", "1"],
        "buffer": [],
    }
    with temporary_profile(out) as profile:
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
        data = (profile / "base/save/quicksave.sav").read_bytes()
        if mode == "compare":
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
        return int(writes), int(seeks), int(ns) / 1e6, data


def overwrite(binary, media, out):
    """A failed F4 must leave a coherent save that a new process can read."""
    out.mkdir(parents=True, exist_ok=True)
    with temporary_profile(out) as profile:

        def save(scene, level, *, refused=False):
            rows, text = drive(
                binary,
                media,
                profile,
                out,
                scene,
                120,
                ["+map", level],
                None if refused else level,
                script=SCRIPTS / "checkpoint.txt",
            )
            if refused:
                require(rows[120]["menu"] == "1", "Failed save hid the error menu")
            return text

        def contents():
            return {p.suffix: p.read_bytes() for p in folder.glob("quicksave.*")}

        folder = profile / "base/save"
        save("first", "gvillage")
        save_files(profile, "quicksave")
        first = contents()
        header = folder / "quicksave.ssv"
        try:
            header.chmod(0o400)
            log = save("failed", "potears1", refused=True)
        finally:
            header.chmod(0o600)
        require(
            "Could not write save quicksave" in log
            and "Saved game quicksave" not in log,
            "Failed save reported success",
        )
        require(first == contents(), "Failed overwrite changed a slot file")
        drive(
            binary,
            media,
            profile,
            out,
            "recovered",
            120,
            ["+loadgame", "quicksave"],
            "gvillage",
            script=False,
        )
        save("retry", "potears1")
        for suffix, data in first.items():
            backup = folder / ".alice" / f"quicksave{suffix}.bak"
            require(backup.read_bytes() == data, f"Backup mismatch for {suffix}")
        drive(
            binary,
            media,
            profile,
            out,
            "retried",
            120,
            ["+loadgame", "quicksave"],
            "potears1",
            script=False,
        )
        print("PASS failed overwrite, cold recovery, retry and backup")


def main():
    p = check_parser(__doc__, "save-io", BINARY)
    p.add_argument(
        "--reference-binary",
        type=Path,
        help="Also compare each archive against an independent automation build",
    )
    args = p.parse_args()
    for edition, media, root in editions(args):
        overwrite(args.binary, media, root / "overwrite")
        for level in ("gvillage", "potears1", "tower2"):
            out = root / level
            out.mkdir(parents=True, exist_ok=True)
            direct, buffered, reference = (
                trial(args.binary, media, out, level, mode)
                for mode in ("direct", "buffer", "compare")
            )
            require(
                direct[:2] == buffered[:2] == reference[:2],
                "Different save operation counts",
            )
            # A mirror sees the same source memory as the writer. Only
            # independent runs can expose uninitialized serialized fields.
            require(
                direct[3] == buffered[3] == reference[3],
                f"{edition} {level}: save bytes differ between fresh processes",
            )
            if args.reference_binary:
                other = out / "reference"
                other.mkdir(exist_ok=True)
                baseline = trial(args.reference_binary, media, other, level, "direct")
                require(
                    direct[3] == baseline[3],
                    f"{edition} {level}: save bytes differ between builds",
                )
            print(
                f"PASS {edition} {level} {buffered[0]} writes, {buffered[1]} seeks, "
                f"{direct[2]:.1f} ms direct, {buffered[2]:.1f} ms buffered, "
                f"{len(buffered[3])} identical bytes"
            )


if __name__ == "__main__":
    main()
