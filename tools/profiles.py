"""Switch editions, keeping saves and configuration in one disposable user directory."""

import argparse
import hashlib
import tempfile
from pathlib import Path

from playtest import MEDIA, ROOT
from session import SCRIPTS, drive, require, save_files, save_header


def fingerprint(profile):
    return {
        file.name: hashlib.sha256(file.read_bytes()).digest()
        for file in (profile / "base/save").glob("quicksave.*")
    }


def exercise(binary, out):
    out.mkdir(parents=True, exist_ok=True)
    saved = {}
    maps = {"win-2011": "gvillage", "disc-2000": "pandemonium"}
    with tempfile.TemporaryDirectory(prefix="Alice – ", dir=out) as tmp:
        users = Path(tmp)
        for edition in (*MEDIA, "win-2011"):
            data = ROOT / ".local/refs" / MEDIA[edition]
            year = edition[-4:]
            profile = users / year
            level = maps[edition]
            first = year not in saved
            # Test the outer 2011 directory, the disc base, and the inner bin.
            selection = data.parent if first and year == "2011" else data
            if year == "2000":
                selection = data / "base"
            scene = "select" if first else "switch-back"
            folder = out / edition
            _, text = drive(
                binary,
                selection,
                None,
                folder,
                scene,
                120,
                ["+set", "name", f"Alice{year}", "+map", level]
                if first
                else ["+loadgame", "quicksave"],
                level,
                script=SCRIPTS / "checkpoint.txt" if first else False,
                user_dir=users,
            )
            require(
                (users / "media.txt").read_text() == str(data.resolve()),
                "Failed to persist the selected game folder",
            )
            require(f"Profile: {profile}\n" in text, "Unexpected writable profile")
            save_files(profile, "quicksave")
            saved_at, name, _ = save_header(profile, "quicksave")
            require(name == level and saved_at > 0, "Saved the wrong level")
            if first:
                saved[year] = fingerprint(profile)
            for other, expected in saved.items():
                require(fingerprint(users / other) == expected, f"Changed {other} save")
                config = (users / other / "base/config.cfg").read_text()
                require(
                    f'seta name "Alice{other}"' in config, f"Changed {other} settings"
                )

            # No --data or --profile. The launcher must remember the edition.
            rows, log = drive(
                binary,
                None,
                None,
                folder,
                "relaunch" if first else "relaunch-again",
                120,
                ["+loadgame", "quicksave"],
                level,
                script=False,
                user_dir=users,
            )
            require(
                f"Edition: {year}\n" in log
                and f"Profile: {profile}\n" in log
                and "Loading game...quicksave" in log
                and int(rows[120]["time"]) > saved_at,
                f"Failed to resume {edition}",
            )
            print(f"PASS {edition} {scene} → relaunch → {level}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=ROOT / "build/port/alice")
    parser.add_argument("--out", type=Path, default=ROOT / "build/profiles")
    args = parser.parse_args()
    exercise(args.binary.resolve(), args.out.resolve())
