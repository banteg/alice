"""Play New Game in four languages and verify the mounted dialogue and overrides."""

import argparse
import re
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile
from zlib import crc32

from control import BINARY
from playtest import MEDIA, ROOT
from session import SCRIPTS, distance, drive, require

LANGUAGES = {
    "en": ("INT", None),
    "de": ("DEU", "base_g.pk3"),
    "fr": ("FRA", "base_f.pk3"),
    "es": ("ESN", "base_s.pk3"),
}
FILES = ("ui/main.urc", "sound/character/alice/vo/alc001.wav", "dialog/alice.tlk")


def file_info(pack, key):
    with ZipFile(pack) as z:
        entry = next(i for i in z.infolist() if i.filename.lower() == key)
        return entry.file_size, entry.CRC


def touches(log, expected):
    found = {
        key: (int(size), int(crc, 16))
        for key, size, crc in re.findall(
            r"^TOUCH (\S+) (\d+) ([a-f0-9]+)$", log, re.MULTILINE
        )
    }
    require(found == expected, f"Read {found}, expected {expected}")


def title(binary, media, out, lang):
    base = media / "base"
    _, stock = LANGUAGES[lang]
    expected = {}
    for key in FILES:
        pack = "pak4_english.pk3" if key.startswith("dialog/") else "pak0.pk3"
        expected[key] = file_info(base / "loc" / stock if stock else base / pack, key)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        profile = Path(tmp)
        script = profile / "title.txt"
        source = (SCRIPTS / "title.txt").read_text()
        if lang == "fr":
            source = source.replace("down W", "down Z").replace("up W", "up Z")
        script.write_text(
            source
            + "".join(f"{695 + i} cmd touchFile {key}\n" for i, key in enumerate(FILES))
        )
        rows, log = drive(
            binary,
            media,
            profile,
            out,
            f"title-{lang}",
            710,
            [],
            voices=("music", "cinematic", "effects"),
            language=lang,
            script=script,
        )
        touches(log, expected)
        require(
            rows["title"]["menu"] == "1"
            and rows["movie"]["client"] == "9"
            and "playing opening.roq" in log
            and rows["control"]["cinematic"] == "0"
            and rows["moved"]["skill"] == "1"
            and distance(rows["control"], rows["moved"]) > 100,
            f"{lang} did not start and move in the village",
        )


def overrides(binary, media, out):
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        profile = Path(tmp)
        root = profile / "base"
        for code, _ in LANGUAGES.values():
            folder = root / "loc" / code
            folder.mkdir(parents=True)
            # Create in reverse order so directory enumeration isn't the oracle.
            for name in ["z-last.PK3", "a-first.pk3"]:
                with ZipFile(folder / name, "w") as pack:
                    pack.writestr("dialog/probe.txt", f"{code}-{name}")
                    if name.startswith("a-"):
                        pack.writestr("dialog/extra.txt", code)
        with ZipFile(root / "zz-profile.pk3", "w") as pack:
            pack.writestr("dialog/probe.txt", "other")
            pack.writestr("test/profile", "shared")
        script = profile / "read.txt"
        for lang, (code, _) in LANGUAGES.items():
            expected = {
                "dialog/probe.txt": f"{code}-z-last.PK3",
                "dialog/extra.txt": code,
                "test/profile": "shared",
            }
            script.write_text(
                "".join(
                    f"{30 + i} cmd touchFile {key}\n" for i, key in enumerate(expected)
                )
            )
            _, log = drive(
                binary,
                media,
                profile,
                out,
                f"packs-{lang}",
                80,
                ["+map", "gvillage"],
                language=lang,
                script=script,
            )
            touches(log, {k: (len(v), crc32(v.encode())) for k, v in expected.items()})


def reject_missing(binary, media, out):
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        p = subprocess.run(
            [
                binary,
                "--data",
                media,
                "--profile",
                tmp,
                "--hidden",
                "--frames",
                "3",
                "--language",
                "de",
            ],
            capture_output=True,
            check=False,
            timeout=30,
        )
        require(
            p.returncode != 0 and b"Missing language data" in p.stdout + p.stderr,
            "English disc silently accepted unavailable German",
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--out", type=Path, default=ROOT / "build/localization")
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for lang in LANGUAGES:
        title(args.binary, ROOT / ".local/refs" / MEDIA["win-2011"], args.out, lang)
    disc = ROOT / ".local/refs" / MEDIA["disc-2000"]
    overrides(args.binary, disc, args.out)
    reject_missing(args.binary, disc, args.out)
    print(
        "Verified four localized New Games, sorted language packs and missing data handling"
    )


if __name__ == "__main__":
    main()
