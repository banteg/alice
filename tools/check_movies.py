"""Decode each retail RoQ to EOF and check the chunk count against the archive."""

import argparse
import math
import re
import struct
import tempfile
from pathlib import Path
from zipfile import ZipFile

from control import BINARY, drive
from playtest import MEDIA, ROOT, snapshots
from session import require

MOVIES = ("ealogo", "roguelogo", "opening", "ending")


def contents(data):
    """Read the retail chunk boundaries independently of the game decoder."""
    magic, _, fps = struct.unpack_from("<HIH", data)
    require(magic == 0x1084 and fps, "Invalid retail RoQ header")
    cursor = 8
    frames = 0
    while cursor < len(data):
        tag, size, _ = struct.unpack_from("<HIH", data, cursor)
        cursor += 8 + size
        frames += tag == 0x1011
    require(cursor == len(data) and frames, "Incomplete retail movie")
    return frames, fps, len(data)


def verify(log, name, expected):
    frames, fps, size = expected
    ends = re.findall(
        r"^ROQ end frames=(\d+) fps=(\d+) bytes=(\d+) size=(\d+)$", log, re.MULTILINE
    )
    require(
        f"playing {name}.roq\n" in log
        and [tuple(map(int, end)) for end in ends] == [(frames, fps, size, size)],
        f"{name}: expected {frames} frames at {fps} fps in {size} bytes, got {ends}",
    )


def play(binary, edition, out, name, expected, step):
    out.mkdir(parents=True, exist_ok=True)
    frames, fps, _ = expected
    duration = math.ceil(frames * 1000 / (fps * step))
    image = out / "movie.png"
    image.unlink(missing_ok=True)
    with (
        tempfile.TemporaryDirectory(dir=out) as tmp,
        drive(
            edition,
            Path(tmp),
            out,
            binary=binary,
            start=["+cinematic", name + ".roq"],
            limit=duration + 30,
            step=step,
        ) as game,
    ):
        game.step(duration // 2)
        require(game.step(1, f"capture {image}")["client"] == "9", f"{name}: no video")
        game.step(duration - game.frame + 8)
    text = (out / "game.log").read_text()
    verify(text, name, expected)
    rows = snapshots(text)
    active = [r for r in rows if r["client"] == "9"]
    require(
        abs(len(active) - duration) <= 1
        and rows[-1]["client"] != "9"
        and image.stat().st_size > 4096
        and re.search(r"^NATIVE audio .*cinematic=1 ", text, re.MULTILINE),
        f"{name}: expected video for {duration} ticks with soundtrack, got {len(active)}",
    )
    print(
        f"PASS {edition} {name}: {frames} frames, {fps} fps, {step} ms step", flush=True
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--out", type=Path, default=ROOT / "build/movies")
    p.add_argument("--step", type=int, default=50, choices=range(1, 101), metavar="MS")
    args = p.parse_args()
    for edition, folder in MEDIA.items():
        with ZipFile(ROOT / ".local/refs" / folder / "base/pak3.pk3") as pack:
            for name in MOVIES:
                expected = contents(pack.read(f"video/{name}.roq"))
                play(
                    args.binary,
                    edition,
                    args.out.resolve() / edition / name,
                    name,
                    expected,
                    args.step,
                )


if __name__ == "__main__":
    main()
