"""Check scene cues and lip selection against the installed voices."""

import io
import math
import re
import wave
from itertools import pairwise
from zipfile import ZipFile
from zlib import crc32

from control import BINARY
from localization import LANGUAGES
from playtest import check_parser, editions, temporary_profile
from session import drive, require

CAT = "sound/character/cheshire_cat/vo/"
CPL = "sound/character/caterpillar/vo/"
QUEEN = "sound/character/queen/vo/"
MIRROR = CAT + "catz306.wav"
INTRO = QUEEN + "qnr002.wav"


def pack(media, lang):
    name = LANGUAGES[lang][1]
    return media / "base" / ("loc/" + name if name else "pak0.pk3")


def seconds(data):
    with wave.open(io.BytesIO(data)) as sound:
        return sound.getnframes() / sound.getframerate()


def play(binary, media, out, lang, level, thread, frames, *, retail=False):
    with temporary_profile(out) as profile:
        script = profile / "scene.txt"
        script.write_text("105 down F8\n107 up F8\n")
        args = ["+bind", "F8", "testthread", thread, "+devmap", level]
        if retail:
            args = ["+set", "com_retailData", "1", *args]
        name = f"{level}-{lang}" + ("-retail" if retail else "")
        _, log = drive(
            binary,
            media,
            profile,
            out,
            name,
            frames,
            args,
            level,
            script=script,
            language=lang,
            audio=True,
        )
    return log


def cues(log, track):
    matches = re.findall(
        rf"^DIALOG (\d+) {re.escape(track)} ([-.\d]+) (\d+)$", log, re.MULTILINE
    )
    require(len(matches) == 1, f"Expected one {track}, got {matches}")
    start, duration, count = matches[0]
    return int(start), float(duration), int(count)


def mirror(binary, media, out, lang, retail=False):
    log = play(binary, media, out, lang, "hatter1", "mirror_cat", 415, retail=retail)
    start, length, count = cues(log, MIRROR)
    fade = re.search(r"^DISAPPEAR (\d+)$", log, re.MULTILINE)
    with ZipFile(pack(media, lang)) as z:
        duration = seconds(z.read(MIRROR))
    if retail:
        require((length, count) == (-1, 0), "Expected missing English timing")
        duration = 0
    else:
        require(abs(length - duration) < 0.00001 and count > 0, "Bad Cat timing")
    require(
        fade and int(fade[1]) - start == 4000 + 50 * math.ceil(20 * duration),
        f"Wrong disappearance cue in {lang}",
    )


def check_queen(log, media, lang):
    lines = []
    with ZipFile(pack(media, lang)) as z:
        for i in range(2, 5):
            path = QUEEN + f"qnr00{i}.wav"
            start, length, count = cues(log, path)
            duration = seconds(z.read(path))
            require(
                abs(length - duration) < 0.00001 and count > 0, f"Bad {path} timing"
            )
            lines.append((start, duration))
    for (start, duration), (following, _) in pairwise(lines):
        gap = following - start - 1000 * duration
        require(300 <= gap < 350, f"Unexpected pause in {lang} of {gap:.1f} ms")


def restore_german(binary, media, out):
    # Saves contain the compiled script, including the three-second pause.
    with temporary_profile(out) as profile:
        script = profile / "queen.txt"
        script.write_text("116 cmd savegame queen\n")
        drive(
            binary,
            media,
            profile,
            out,
            "queen-save",
            149,
            ["+set", "com_retailData", "1", "+devmap", "qlair"],
            "qlair",
            script=script,
            language="de",
        )
        script.write_text("104 cmd testthread QLair_Body_Dialog\n")
        _, log = drive(
            binary,
            media,
            profile,
            out,
            "queen-restore",
            900,
            ["+set", "developer", "1", "+set", "cheats", "1", "+loadgame", "queen"],
            "qlair",
            script=script,
            language="de",
        )
    require("ARCHIVE read slot=queen " in log, "Missing German save restore")
    check_queen(log, media, "de")


def probe(binary, media, out, lang, tracks, layer=None):
    # Also exercise the metadata path with sound disabled.
    with temporary_profile(out) as profile:
        if layer:
            loc = profile / "base/loc" / LANGUAGES[lang][0]
            loc.mkdir(parents=True)
            with ZipFile(loc / "override.pk3", "w") as z:
                for key, data in layer.items():
                    z.writestr(key, data)
        script = profile / "lips.txt"
        script.write_text(
            "".join(f"{30 + i} cmd lipInfo {path}\n" for i, path in enumerate(tracks))
        )
        name = f"lips-{lang}" + ("-override" if layer else "")
        _, log = drive(
            binary,
            media,
            profile,
            out,
            name,
            80,
            ["+map", "gvillage"],
            language=lang,
            script=script,
        )
    found = {
        path: (float(length), int(count), int(checksum, 16))
        for path, length, count, checksum in re.findall(
            r"^LIP (\S+) ([-.\d]+) (\d+) ([a-f0-9]+)$", log, re.MULTILINE
        )
    }
    require(set(found) == set(tracks), f"Missing lip observations in {name}")
    return found


def check_files(binary, media, out, lang):
    if lang == "en":
        paths = [CAT + f"catz{i}.wav" for i in (218, 304, 305, 306, 307, 312, 501)]
    else:
        paths = [CPL + f"cpl{i:03}.wav" for i in range(7, 11)]
    found = probe(binary, media, out, lang, paths)
    with ZipFile(pack(media, lang)) as z:
        for path, (length, count, checksum) in found.items():
            duration = seconds(z.read(path))
            require(abs(length - duration) < 0.00001, f"Wrong duration for {path}")
            require(
                count == math.ceil(20 * duration) + 1, f"Wrong sample count for {path}"
            )
            if lang == "es":
                old = path.replace("/vo/", "/vo/old/")
                require(z.read(path) == z.read(old), f"Different takes for {path}")
                values = z.read(old[:-3] + "lip").split()
                require(
                    crc32(bytes(map(int, values[2:]))) == checksum,
                    f"Wrong lip for {path}",
                )


def overrides(binary, media, out):
    with ZipFile(pack(media, "en")) as z:
        wave_data = bytearray(z.read(CAT + "catz304.wav"))
        wave_data[-1] ^= 1
    custom = {MIRROR[:-3] + "lip": b"1.25 2 42 0\n", CAT + "catz304.wav": wave_data}
    found = probe(binary, media, out, "en", [MIRROR, CAT + "catz304.wav"], custom)
    require(found[MIRROR] == (1.25, 2, crc32(bytes([42, 0]))), "Replaced custom lip")
    require(found[CAT + "catz304.wav"] == (-1, 0, 0), "Replaced custom audio timing")

    with ZipFile(pack(media, "de")) as z:
        path = "maps/qlair.scr"
        changed = z.read(path).replace(b"\r\n", b" \n", 1)
        duration = float(z.read(INTRO[:-3] + "lip").split()[0])
    found = probe(binary, media, out, "de", [INTRO], {path: changed})
    require(found[INTRO][0] == duration, "Patched only half of the German pair")


if __name__ == "__main__":
    args = check_parser(__doc__, "dialogue", BINARY).parse_args()
    for edition, media, out in editions(args):
        mirror(args.binary, media, out, "en", retail=True)
        check_files(args.binary, media, out, "en")
        if edition == "win-2011":
            check_files(args.binary, media, out, "es")
            overrides(args.binary, media, out)
            restore_german(args.binary, media, out)
        for lang in LANGUAGES if edition == "win-2011" else ["en"]:
            mirror(args.binary, media, out, lang)
            scene = play(
                args.binary, media, out, lang, "qlair", "QLair_Body_Dialog", 1030
            )
            check_queen(scene, media, lang)
        print(f"PASS {edition} · dialogue timing")
