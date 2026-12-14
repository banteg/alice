"""Measure alternate movie encodes against every frame of the English retail RoQs."""

import argparse
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from check_movies import MOVIES, contents
from workspace import ROOT

# All candidates use 2 s keyframe intervals and the same 8-bit 4:2:0 input.
# Keep the external MP3 untouched and out of the video size comparison.
ENCODERS = {
    "h264": ["libx264", "-preset", "slow", "-crf", "18"],
    "vp9": ["libvpx-vp9", "-cpu-used", "3", "-row-mt", "1", "-crf", "24", "-b:v", "0"],
    "av1": ["libsvtav1", "-preset", "5", "-crf", "24", "-svtav1-params", "lp=4"],
}


def ffmpeg(*args):
    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-y", *args],
        check=False,
        stderr=subprocess.PIPE,
        text=True,
    )
    if result.returncode:
        raise RuntimeError(result.stderr)
    return result.stderr


def benchmark(pack, name, tmp):
    info = pack.getinfo(f"video/{name}.roq")
    data = pack.read(info)
    count, fps, _ = contents(data)
    src = tmp / "retail.roq"
    src.write_bytes(data)
    # The retail final chunk has no trailing marker. Check decoded length
    # independently of the FFmpeg demuxer's end-of-file diagnostic.
    raw = tmp / "reference.yuv"
    ffmpeg(
        "-i",
        src,
        "-vf",
        "scale=in_range=full:out_range=tv,format=yuv420p",
        "-fps_mode",
        "passthrough",
        "-f",
        "rawvideo",
        raw,
    )
    if raw.stat().st_size != count * 512 * 256 * 3 // 2:
        raise ValueError(f"Incomplete reference for {name}")
    source = [
        "-f",
        "rawvideo",
        "-pixel_format",
        "yuv420p",
        "-s",
        "512x256",
        "-r",
        str(fps),
        "-i",
        raw,
    ]
    print(
        f"{name} {count} frames at {fps} fps, PK3 {info.compress_size / 2**20:.3f} MiB"
    )
    for label, encoder in ENCODERS.items():
        movie = tmp / "encoded.mkv"
        stats = tmp / "stats.txt"
        ffmpeg(*source, "-c:v", *encoder, "-g", str(fps * 2), movie)
        log = ffmpeg(
            "-xerror",
            "-i",
            movie,
            *source,
            "-lavfi",
            f"[0:v]settb=1/{fps},setpts=N[encoded];"
            f"[1:v]settb=1/{fps},setpts=N[original];"
            f"[encoded][original]ssim=stats_file={stats}:shortest=1",
            "-f",
            "null",
            "-",
        )
        if len(stats.read_text().splitlines()) != count or not re.search(
            rf"frame=\s*{count}\b", log
        ):
            raise ValueError(f"Frame count mismatch for {label} on {name}\n{log}")
        ssim = re.search(r"All:([0-9.]+)", log)[1]
        print(
            f"  {label} {movie.stat().st_size / 2**20:.3f} MiB, SSIM {ssim}", flush=True
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base", type=Path, default=ROOT / ".local/refs/win-2011/bin/base"
    )
    args = parser.parse_args()
    with TemporaryDirectory() as tmp, ZipFile(args.base / "pak3.pk3") as pack:
        for name in MOVIES:
            benchmark(pack, name, Path(tmp))
