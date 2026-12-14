"""Check client lighting and brush triggers across a mid-action quicksave."""

import re
import struct
import tempfile
from pathlib import Path

from control import BINARY, events
from playtest import MEDIA, ROOT
from session import SCRIPTS, archive_sample, drive, require

BLACK = "0.000,0.000,0.000,0.000"
LIT = "0.480,0.480,0.480,1.000"


def probe(log, pattern, color):
    match = re.search(
        r"^PROBE triggers=(\d+) blocked=(\d+) style=(\S*)$", log, re.MULTILINE
    )
    require(match, "Missing game probe")
    count, blocked, style = match.groups()
    require(int(count) and blocked == "0", f"Blocked brush triggers: {match[0]}")
    require(style == pattern, f"Unexpected server style: {style!r}")
    require(f"PROBE style RGBA={color}" in log, "Wrong client light color")
    return count


def run(edition):
    media = ROOT / ".local/refs" / MEDIA[edition]
    out = ROOT / "build/save-state" / edition
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        profile = Path(tmp)
        script = out / "save.txt"
        route = events(SCRIPTS / "village-exit.txt")
        script.write_text(
            "".join(f"{n} {action}\n" for n, action in route if n < 1790)
            + "1780 cmd test_style_color\n1781 cmd test_save_state maz\n"
            "1790 press 1\n1795 down F4\n1797 up F4\n1800 release 1\n"
            "1802 cmd test_style_color\n"
        )
        settings = [
            "+set",
            "test_save_anim",
            "1",
            "+set",
            "sensitivity",
            "5",
            "+set",
            "m_yaw",
            "0.02",
        ]
        _, log = drive(
            BINARY,
            media,
            profile,
            out,
            "save",
            1810,
            settings,
            script=script,
            audio=True,
        )
        count = probe(log, "maz", LIT)
        require(f"PROBE style RGBA={BLACK}" in log, "Missing style retained color")
        saved = archive_sample(log, "write", "quicksave")
        checkpoint = log.split("ARCHIVE write slot=quicksave ", 1)[1]
        require("PROBE animation=knife_att_" in checkpoint, "Expected an active attack")
        animation = re.search(
            r"^PROBE archived torso=\d+ legs=\d+$", checkpoint, re.MULTILINE
        )
        require(animation, "Missing animation record")
        path = profile / "base/save/quicksave.ssv"
        data = path.read_bytes()
        # The old server file ended with a square matrix of portal reference counts.
        header = struct.calcsize("<Ii64s64s64s")
        (areas,) = struct.unpack_from("<i", data, header)
        end = header + 4 * (1 + areas**2)
        require(data[end:].endswith(b"\x03\0\0\0maz"), "Missing saved style")
        script = out / "load.txt"
        script.write_text("30 cmd test_save_state\n32 cmd test_style_color\n")
        for scene, pattern, color in (("restored", "maz", LIT), ("legacy", "", BLACK)):
            if scene == "legacy":
                path.write_bytes(data[:end])
            _, log = drive(
                BINARY,
                media,
                profile,
                out,
                scene,
                70,
                [*settings, "+loadgame", "quicksave"],
                script=script,
            )
            require(animation[0] in log, "Restored animation differs")
            require(probe(log, pattern, color) == count, "Brush trigger count changed")
            require(
                archive_sample(log, "read", "quicksave") == saved,
                "Player state changed",
            )
        print(
            f"PASS {edition}: {count} brush triggers, client light and legacy restore"
        )


if __name__ == "__main__":
    for edition in MEDIA:
        run(edition)
