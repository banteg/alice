"""Compare real UI, movie, world, HUD and save captures at the same height."""

import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path

from playtest import MEDIA, ROOT
from session import SCRIPTS, drive, require, save_files

# Compare with a fresh 4:3 run at each height to avoid scaling the references.
SIZES = {720: (1152, 1280, 1680), 768: (1366,)}
CAPTURES = {340: "menu", 390: "difficulty", 450: "movie", 550: "scene", 690: "game"}


def capture(binary, media, out, w, h, *, commands=()):
    out.mkdir(parents=True, exist_ok=True)
    script = []
    for line in (SCRIPTS / "title.txt").read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        frame, op, arg = line.split(maxsplit=2)
        if op == "move":
            # The GUI cursor travels in canvas pixels. Aim at the same buttons.
            x, y = (round(int(d) * h / 480) for d in arg.split())
            line = f"{frame} move {x} {y}"
        script.append(line)
        if name := CAPTURES.get(int(frame)):
            script.append(f"{frame} capture {out / name}.png")
    script += [
        "720 down F4",
        "722 up F4",
        f"746 capture {out / 'quicksave.png'}",
        "770 down Escape",
        "772 up Escape",
        "820 sample paused",
        f"820 capture {out / 'pause.png'}",
        "830 down Escape",
        "832 up Escape",
        "870 sample resumed",
    ]
    for name in (*CAPTURES.values(), "quicksave", "pause"):
        (out / f"{name}.png").unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        profile = Path(tmp)
        path = profile / "clicks.txt"
        path.write_text("\n".join(script) + "\n")
        r, log = drive(
            binary,
            media,
            profile,
            out,
            "view",
            890,
            list(commands),
            script=path,
            audio=True,
            size=f"{w}x{h}",
        )
        require(f" | {w}x{h}\n" in log, "Unexpected drawable size")
        require(
            r["title"]["menu"] == "1"
            and r["movie"]["client"] == "9"
            and "playing opening.roq" in log
            and r["arrival"]["cinematic"] == "1"
            and r["moved"]["skill"] == "1"
            and r["paused"]["menu"] == "1"
            and r["resumed"]["menu"] == "0",
            f"Input failed at {w}x{h}",
        )
        save_files(profile, "quicksave")
        shutil.copyfile(profile / "base/save/quicksave.tga", out / "save.tga")
        return log


def pixels(path):
    return subprocess.check_output(
        ["magick", path, "-alpha", "off", "-depth", "8", "rgb:-"]
    )


def crop(data, width, start, length):
    stride = width * 3
    return b"".join(
        data[j : j + length * 3] for j in range(start * 3, len(data), stride)
    )


def mean_error(a, b):
    return sum(abs(x - y) for x, y in zip(a, b, strict=True)) / len(a)


def vial(p, width, h, right, dx=0, dy=0):
    x = (width - h // 40 if right else h // 120) + dx
    top, bottom = h // 3 + dy, 2 * h // 3 + dy
    return crop(p[width * top * 3 : width * bottom * 3], width, x, h // 60)


def compare(base, out, w, h):
    ref = 4 * h // 3
    left = (w - ref) // 2
    for name in ("menu", "difficulty", "movie", "pause", "scene", "game"):
        narrow = pixels(base / f"{name}.png")
        wide = pixels(out / f"{name}.png")
        require(
            len(narrow) == 3 * ref * h and len(wide) == 3 * w * h, "Bad capture size"
        )
        center = crop(wide, w, left, ref)
        sides = crop(wide, w, 0, left) + crop(wide, w, left + ref, w - left - ref)
        if name not in ("scene", "game"):
            require(
                # A translated textured quad can round a channel by one level.
                not any(sides)
                and (narrow == center or mean_error(narrow, center) < 0.001),
                f"{name} stretched or leaking into bars",
            )
            continue
        # A cropped or pillarboxed world fails one of these checks. Exclude
        # the HUD at both edges and tolerate small rasterization differences.
        margin = ref // 8
        a, b = (crop(p, ref, margin, ref - 2 * margin) for p in (narrow, center))
        error = mean_error(a, b)
        require(
            error < 1 and sum(sides) / len(sides) > 5,
            f"Wrong {name} framing ({error:.3f})",
        )
        if name == "game":
            # Match the opaque inner strip of each vial against its 4:3 position.
            for right in (False, True):
                a, b = vial(narrow, ref, h, right), vial(wide, w, h, right)
                require(mean_error(a, b) < 3, "Displaced HUD")
    a, b = ((p / "save.tga").read_bytes()[18:] for p in (base, out))
    require(
        mean_error(a, b) < 1,
        "Distorted save thumbnail",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--edition", choices=MEDIA)
    p.add_argument("--binary", type=Path, default=ROOT / "build/port/alice")
    p.add_argument("--out", type=Path, default=ROOT / "build/widescreen")
    args = p.parse_args()
    if not shutil.which("magick"):
        p.error("Install ImageMagick to compare the PNG captures.")
    for edition in [args.edition] if args.edition else MEDIA:
        media = ROOT / ".local/refs" / MEDIA[edition]
        root = args.out.resolve() / edition
        for height, widths in SIZES.items():
            ref = 4 * height // 3
            base = root / f"{ref}x{height}"
            capture(args.binary, media, base, ref, height)
            for width in widths:
                out = root / f"{width}x{height}"
                capture(args.binary, media, out, width, height)
                compare(base, out, width, height)
                print(
                    f"PASS {edition} {width}x{height} against {base.name}", flush=True
                )


if __name__ == "__main__":
    main()
