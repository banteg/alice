"""Compare live window gamma to an independent lookup on uncorrected frames."""

import argparse
import re
import shutil
import tempfile
from pathlib import Path

from check_widescreen import crop, pixels
from control import BINARY
from playtest import MEDIA, ROOT
from session import SCRIPTS, drive, require

# Change the ramp during the opening scene, return to identity, then brighten play.
RAMPS = {15: 2, 45: 0.5, 72: 1, 97: 1.5}
STRICT_GL = ["+set", "r_ignoreGLErrors", "0"]
AA = ["+set", "r_multisamples", "4", "+set", "r_ssaa", "1.5"]


def frames(binary, media, out, live, filters):
    name = "live" if live else "identity"
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        profile = Path(tmp)
        script = profile / "ramp.txt"
        actions = []
        for n, gamma in RAMPS.items():
            actions.append(f"{n} cmd set r_gamma {gamma if live else 1}")
            if n == 45:
                actions.extend(["58 down Escape", "61 up Escape"])
            actions.append(f"{n + 19} capture {out}/{name}{n}.png")
            actions.append(f"{n + 20} cmd screenshot shot{n}")
        script.write_text("\n".join(actions) + "\n")
        _, log = drive(
            binary,
            media,
            profile,
            out,
            name,
            130,
            [*STRICT_GL, *filters, "+set", "r_gamma", "1", "+map", "gvillage"],
            script=script,
            size="641x481",
        )
        require("GAMMA: window" in log, "Presentation shader unavailable")
        result = {}
        for n in RAMPS:
            # Both SDL capture and the in-engine TGA command must reflect one pass.
            result[n] = (
                pixels(out / f"{name}{n}.png"),
                (profile / f"base/screenshots/shot{n}.tga").read_bytes()[18:],
            )
        return result


def compare(binary, media, out, filters):
    out.mkdir(parents=True, exist_ok=True)
    raw = frames(binary, media, out, False, filters)
    adjusted = frames(binary, media, out, True, filters)
    for n, gamma in RAMPS.items():
        table = bytes(int(255 * (i / 255) ** (1 / gamma) + 0.5) for i in range(256))
        for original, actual in zip(raw[n], adjusted[n], strict=True):
            require(
                len(original) == 641 * 481 * 3 and len(set(original)) > 64,
                "Missing scene or incorrect row stride",
            )
            require(
                original.translate(table) == actual,
                f"Wrong colors at gamma {gamma} in {out}",
            )


def slider(binary, media, out):
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        profile = Path(tmp)
        script = (SCRIPTS / "gamma.txt").read_text()
        thumbs = [out / "thumb-idle.png", out / "thumb-focused.png"]
        for path in thumbs:
            path.unlink(missing_ok=True)
            script = script.replace(f"sample {path.stem}", f"capture {path}")
        journal = profile / "slider.txt"
        journal.write_text(script)
        rows, _ = drive(
            binary,
            media,
            profile,
            out,
            "gamma",
            345,
            [*STRICT_GL, "+set", "r_gamma", "1", "+map", "gvillage"],
            script=journal,
        )
        # The thumb is centered at gamma 1. Hover on the right end of the
        # track so the cursor stays out of this 10 × 12 interior sample.
        for focused, path in zip((False, True), thumbs, strict=True):
            rgb = crop(pixels(path)[640 * 205 * 3 : 640 * 217 * 3], 640, 183, 10)
            colors = set(zip(rgb[::3], rgb[1::3], rgb[2::3], strict=True))
            require(
                len(colors) > 40 and (sum(rgb[1::3]) > sum(rgb[::3])) == focused,
                f"Expected a textured thumb with a teal tint only on focus in {path}",
            )
        require(
            rows["slider"]["time"] == rows["applied"]["time"]
            and rows["settings"]["menu"] == "1"
            and rows["resumed"]["menu"] == "0"
            and int(rows["resumed"]["time"]) > int(rows["settings"]["time"]),
            "Settings did not stay paused",
        )
        config = (profile / "base/config.cfg").read_text()
        saved = re.search(r'^seta r_gamma "([.0-9]+)"', config, re.MULTILINE)
        require(
            saved and 1.39 < float(saved[1]) < 1.43,
            "Settings failed to save brightness",
        )
        _, log = drive(
            binary,
            media,
            profile,
            out,
            "fallback",
            90,
            [*STRICT_GL, "+set", "r_ignorehwgamma", "1", "+map", "gvillage"],
            script=False,
        )
        require("GAMMA: software" in log, "Texture fallback did not activate")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--out", type=Path, default=ROOT / "build/gamma")
    args = p.parse_args()
    require(shutil.which("magick"), "Install ImageMagick to decode the PNG captures")
    for edition, path in MEDIA.items():
        media = ROOT / ".local/refs" / path
        out = args.out.resolve() / edition
        compare(args.binary, media, out / "standard", [])
        compare(args.binary, media, out / "filtered", AA)
        slider(args.binary, media, out)
        print(
            f"PASS {edition} four ramps, PNG and TGA, MSAA+SSAA, Settings and fallback"
        )


if __name__ == "__main__":
    main()
