"""Drive an unmodified retail profile through SDL and check native player snapshots."""

import argparse
import math
import re
import struct
import subprocess
import tempfile
from pathlib import Path

from playtest import MEDIA, ROOT, check, snapshots
from soundcheck import inspect_mix

SCRIPTS = ROOT / "tests/port"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def vector(row, name="origin"):
    v = tuple(map(float, row[name].split(",")))
    require(len(v) == 3 and all(map(math.isfinite, v)), f"Invalid {name} in {row}")
    return v


def distance(a, b):
    return math.dist(vector(a), vector(b))


def same_player(saved, loaded):
    for field in ("map", "health", "skill"):
        require(saved[field] == loaded[field], f"Restored {field} differs")
    for field in ("origin", "angles"):
        require(
            math.dist(vector(saved, field), vector(loaded, field)) <= 0.01,
            f"Restored {field} differs from {saved[field]} at frame {loaded['frame']}",
        )


def save_files(profile, slot):
    base = profile / "base/save"
    for ext in ("sav", "ssv", "tga"):
        path = base / f"{slot}.{ext}"
        require(path.stat().st_size > 18, f"Empty {path.name}")
    thumbnail = (base / f"{slot}.tga").read_bytes()
    w, h, bits = struct.unpack_from("<HHB", thumbnail, 12)
    require(
        thumbnail[2] == 2
        and (w, h, bits) == (256, 256, 24)
        and len(thumbnail) == 18 + w * h * 3
        and len(set(thumbnail[18:])) > 32,
        "Expected a populated 256 × 256 save thumbnail",
    )


def drive(
    binary,
    media,
    profile,
    out,
    scene,
    frames,
    commands,
    level="gvillage",
    voices=(),
    *,
    script=None,
    size="640x480",
    step=50,
    audio=False,
):
    out.mkdir(parents=True, exist_ok=True)
    log = out / f"{scene}.log"
    image = out / f"{scene}.png"
    mix = out / f"{scene}.wav"
    image.unlink(missing_ok=True)
    args = [
        binary,
        "--data",
        media,
        "--profile",
        profile,
        "--hidden",
        "--size",
        size,
        "--frames",
        str(frames),
        "--step",
        str(step),
        "--capture",
        image,
    ]
    if script is None:
        script = SCRIPTS / f"{scene}.txt"
    if script:
        args += ["--script", script]
    audio = audio or bool(voices)
    if audio:
        mix.unlink(missing_ok=True)
        args += ["--audio-dump", mix]
    args += [
        "+set",
        "r_mode",
        "0",
        "+set",
        "s_initsound",
        str(int(audio)),
        *commands,
    ]
    print(
        f"  {scene} → {log.relative_to(ROOT) if log.is_relative_to(ROOT) else log}",
        flush=True,
    )
    with log.open("wb") as f:
        subprocess.run(
            args, check=True, stdout=f, stderr=subprocess.STDOUT, timeout=180
        )
    text = log.read_text(errors="replace")
    for marker in (
        "ERROR:",
        "FATAL:",
        "Error while loading",
        "Audio decode failed",
        "Audio play failed",
        "AddressSanitizer:",
        "runtime error:",
    ):
        require(marker not in text, f"{marker} in {log}")
    check(text, level, frames)
    require(image.stat().st_size > 4096, f"Missing frame for {scene}")
    if voices:
        inspect_mix(mix, text, voices)
    elif audio:
        require(
            "NATIVE audio " in text and mix.stat().st_size > 44, "Missing audio output"
        )
        mix.unlink()
    rows = {int(row["frame"]): row for row in snapshots(text)}
    for frame, label in re.findall(
        r"^INPUT frame=(\d+) sample (.+)$", text, re.MULTILINE
    ):
        require(label not in rows, f"Duplicate checkpoint {label}")
        rows[label] = rows[int(frame)]
    return rows, text


def title(binary, media, profile, out):
    r, text = drive(
        binary,
        media,
        profile,
        out,
        "title",
        710,
        [],
        voices=("music", "cinematic", "effects"),
    )
    require(r["title"]["menu"] == r["title"]["gui"] == "1", "Missing title menu")
    require(
        "playing opening.roq" in text and r["movie"]["client"] == "9", "Missing movie"
    )
    require(
        r["arrival"]["cinematic"] == "1" and r["control"]["cinematic"] == "0",
        "Village cutscene did not yield control",
    )
    require(
        r["moved"]["skill"] == "1" and distance(r["control"], r["moved"]) > 100,
        "New game did not respond to W",
    )
    return "title → opening movie → village → walking"


def session(binary, media, profile, out):
    r, text = drive(
        binary,
        media,
        profile,
        out,
        "session",
        560,
        ["+map", "gvillage"],
        voices=("effects", "music"),
    )
    require(r["standing"]["cinematic"] == "0", "Cannot skip conversation")
    require(
        r["standing"]["ground"] != "1023"
        and r["airborne"]["ground"] == "1023"
        and vector(r["airborne"])[2] > vector(r["standing"])[2] + 32
        and r["landed"]["ground"] != "1023",
        "Jump or landing failed",
    )
    require(
        abs(vector(r["turned"], "angles")[1] - vector(r["landed"], "angles")[1]) > 5,
        "Mouse did not turn the camera",
    )
    require(distance(r["turned"], r["moved"]) > 100, "W did not move Alice")
    require(
        r["paused"]["menu"] == r["paused"]["gui"] == "1"
        and r[244]["time"] == r["paused"]["time"],
        "Pause menu did not freeze play",
    )
    require(
        r["resumed"]["menu"] == "0"
        and int(r["resumed"]["time"]) > int(r["paused"]["time"]),
        "Did not resume",
    )
    save_files(profile, "quicksave")
    require(text.count("Loading game...quicksave") == 2, "Expected two F1 loads")
    for suffix in ("", "-again"):
        changed, restored = r["changed" + suffix], r["restored" + suffix]
        require(distance(r["saved"], changed) > 50, "Did not leave saved position")
        require(
            int(restored["time"]) < int(changed["time"]),
            "Quickload did not rewind the server",
        )
        same_player(r["saved"], restored)
    resumed, _ = drive(
        binary,
        media,
        profile,
        out,
        "continue",
        140,
        ["+loadgame", "quicksave"],
        voices=("effects",),
    )
    same_player(r["saved"], resumed["restored"])
    require(
        distance(resumed["restored"], resumed["continued"]) > 50,
        "Cannot move after relaunch",
    )
    return f"jump, camera, walk, pause, two quickloads and relaunch at {r['saved']['origin']}"


SCENES = {"title": title, "session": session}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=ROOT / "build/port/alice")
    p.add_argument("--edition", choices=MEDIA)
    p.add_argument("--scene", choices=SCENES)
    p.add_argument("--out", type=Path, default=ROOT / "build/sessions")
    args = p.parse_args()
    for edition in [args.edition] if args.edition else MEDIA:
        out = args.out.resolve() / edition
        out.mkdir(parents=True, exist_ok=True)
        for name in [args.scene] if args.scene else SCENES:
            with tempfile.TemporaryDirectory(dir=out) as profile:
                result = SCENES[name](
                    args.binary.resolve(),
                    ROOT / ".local/refs" / MEDIA[edition],
                    Path(profile),
                    out,
                )
                print(f"PASS {edition} {result}", flush=True)


if __name__ == "__main__":
    main()
