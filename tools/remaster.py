"""Verify the 2011 character pack through the engine's real PK3 reader."""

import argparse
import csv
import re
import tempfile
from pathlib import Path
from zipfile import ZipFile
from zlib import crc32

from control import BINARY
from playtest import MEDIA, ROOT
from session import drive, require


def inventory(media):
    original, updated, extra = {}, {}, {}
    with ZipFile(media / "base/pak1_large.pk3") as texture:
        base = {info.filename.lower(): info for info in texture.infolist()}
    with ZipFile(media / "base/pak5_mod.pk3") as texture:
        overlay = {info.filename.lower(): info for info in texture.infolist()}
    with (ROOT / "tests/fixtures/textures.tsv").open() as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    for row in rows:
        stored = row["overlay_path"].lower()
        name = (
            stored.replace("/cheshire_cat/", "/cheshire/")
            .replace("/morckturtle/", "/mock_turtle/")
            .replace("/cardguard/cardguard_", "/cardguard_")
        )
        entry, old = overlay[stored], base[name]
        require(f"{entry.CRC:08x}" == row["overlay_crc32"], f"Unexpected {stored}")
        require(entry.CRC != old.CRC, f"Expected new art at {name}")
        original[name] = (old.file_size, old.CRC)
        updated[name] = (entry.file_size, entry.CRC)
        if name != stored:
            extra[stored] = updated[name]
    require(len(updated) == 30 and len(extra) == 9, "Texture inventory changed")
    return original, updated, extra


def check(binary, media, out, name, expected, *, disable=False, override=False):
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        profile = Path(tmp)
        if override:
            base = profile / "base"
            base.mkdir()
            expected = expected.copy()
            # Keep the replacement renderable when it overrides the real model.
            with ZipFile(media / "base/pak1_large.pk3") as archive:
                data = archive.read("models/characters/cheshire/skin01.ftx")
            with ZipFile(base / "z-custom.pk3", "w") as pack:
                for path in (
                    "models/characters/cheshire/skin01.ftx",
                    "test/" + "a" * 96,
                ):
                    pack.writestr(path, data)
                    expected[path] = (len(data), crc32(data))
                pack.writestr("test/" + "b" * 1100, b"unused")
                pack.writestr("test/end", b"still readable")
                expected["test/end"] = (14, crc32(b"still readable"))
        script = profile / "read.txt"
        script.write_text(
            "".join(f"{30 + i} cmd touchFile {key}\n" for i, key in enumerate(expected))
            + "95 sample active\n"
        )
        options = ["+set", "fs_remasteredModels", "0"] if disable else []
        _, text = drive(
            binary,
            media,
            profile,
            out,
            name,
            100,
            [*options, "+map", "gvillage"],
            script=script,
        )
        found = {
            key: (int(size), int(crc, 16))
            for key, size, crc in re.findall(
                r"^TOUCH (\S+) (\d+) ([a-f0-9]+)$", text, re.MULTILINE
            )
        }
        for key, wanted in expected.items():
            require(
                found.get(key) == wanted,
                f"{name}: {key} read {found.get(key)}, expected {wanted}",
            )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--out", type=Path, default=ROOT / "build/remaster")
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    retail, disc = (ROOT / ".local/refs" / MEDIA[k] for k in ("win-2011", "disc-2000"))
    original, updated, extra = inventory(retail)
    check(args.binary, retail, args.out, "remastered", updated | extra)
    check(args.binary, retail, args.out, "original", original, disable=True)
    check(args.binary, disc, args.out, "disc", original)
    check(args.binary, retail, args.out, "override", updated, override=True)
    # A publisher-corrected archive can contain both spellings. Make a tiny
    # replacement pack in a disposable media tree and check both names.
    with tempfile.TemporaryDirectory(dir=args.out) as tmp:
        media = Path(tmp).resolve()
        base = media / "base"
        base.mkdir()
        for path in (retail / "base").iterdir():
            if path.name != "pak5_mod.pk3":
                (base / path.name).symlink_to(path)
        correct = "models/characters/cheshire/skin01.ftx"
        old = "models/characters/cheshire_cat/skin01.ftx"
        with (
            ZipFile(retail / "base/pak1_large.pk3") as large,
            ZipFile(retail / "base/pak5_mod.pk3") as mod,
            ZipFile(base / "pak5_mod.pk3", "w") as pack,
        ):
            pack.writestr(correct, large.read(correct))
            pack.writestr(old, mod.read("models/characters/Cheshire_Cat/skin01.ftx"))
        check(args.binary, media, args.out, "corrected", original | {old: extra[old]})
    print(
        "Verified sizes and CRCs for 30 replacement textures, 9 aliases, original profiles and mod priority"
    )


if __name__ == "__main__":
    main()
