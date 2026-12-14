"""Trace smoothed cameras and compare the far fog pass on the same village frame."""

import re
import tempfile
from pathlib import Path

from check_widescreen import pixels
from control import BINARY
from playtest import MEDIA, ROOT
from session import drive, require


def frame(edition, mode):
    out = ROOT / "build/visibility" / edition
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        profile = Path(tmp)
        script = profile / "view.txt"
        script.write_text(
            "60 down Escape\n62 up Escape\n"
            "110 down W\n180 up W\n190 move 900 0\n"
            "210 move 900 0\n230 move 900 0\n250 move 900 0\n"
        )
        options = {
            "r_ignoreGLErrors": 0,
            "r_gamma": 1,
            "r_useglfog": 0,
            "r_farplane": 400,
            "r_farplane_nocull": 1,
            "r_farplane_color": "1 0 1",
            "test_cameraTrace": 1,
            "test_skipFarFog": int(mode == "baseline"),
            "r_ext_multitexture": int(mode != "single"),
            "sensitivity": 5,
            "m_yaw": 0.02,
        }
        args = [x for k, v in options.items() for x in ("+set", k, str(v))]
        _, log = drive(
            BINARY,
            ROOT / ".local/refs" / MEDIA[edition],
            profile,
            out,
            mode,
            275,
            [*args, "+map", "gvillage"],
            script=script,
        )
        return log, pixels(out / f"{mode}.png")


def check(edition):
    normal, image = frame(edition, "normal")
    baseline, previous = frame(edition, "baseline")
    single, _ = frame(edition, "single")
    clips = re.findall(
        r"^CAMERA clip time=\d+ fraction=([\d.]+) entity=1022 distance=([\d.]+)$",
        normal,
        re.MULTILINE,
    )
    require(
        any(0 < float(f) < 1 and float(d) > 0 for f, d in clips),
        "Camera never clipped against the level",
    )
    boundary = re.search(r"FOG boundary vertices=(\d+) beyond=(\d+) skip=0", normal)
    require(
        boundary and 0 < int(boundary[2]) < int(boundary[1]),
        "No geometry straddled the fog limit",
    )
    require(boundary[0].replace("skip=0", "skip=1") in baseline, "Unmatched baseline")
    require("FOG boundary" not in single, "Extra fog pass without multitexturing")

    # A saturated magenta fog color distinguishes fog from the village textures.
    def coverage(data):
        return sum(data[i : i + 3] == b"\xff\x00\xff" for i in range(0, len(data), 3))

    before, after = coverage(previous), coverage(image)
    require(0 < before < after < 640 * 480 // 2, "Unexpected far fog coverage")
    print(
        f"PASS {edition} {len(clips)} camera corrections, fog pixels {before} -> {after}"
    )


if __name__ == "__main__":
    for edition in MEDIA:
        check(edition)
