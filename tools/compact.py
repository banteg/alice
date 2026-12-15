"""Convert verified English web data to the smaller, local-only v2 format."""

import ctypes
import io
import struct
import subprocess
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from check_movies import contents
from stream_video import ENCODERS, ffmpeg


def movie(data, tmp):
    frames, fps, _ = contents(data)
    src, dst = tmp / "movie.roq", tmp / "movie.ivf"
    src.write_bytes(data)
    ffmpeg(
        "-i",
        src,
        "-vf",
        "scale=in_range=full:out_range=tv,format=yuv420p",
        "-fps_mode",
        "passthrough",
        "-c:v",
        *ENCODERS["av1"],
        "-g",
        str(fps * 2),
        dst,
    )
    encoded = dst.read_bytes()
    header = struct.unpack_from("<4sHH4sHHIII", encoded)
    if header != (b"DKIF", 0, 32, b"AV01", 512, 256, 30, 1, frames) or fps != 30:
        raise ValueError(f"Unexpected IVF header: {header}")
    pos = 32
    for i in range(frames):
        size, timestamp = struct.unpack_from("<IQ", encoded, pos)
        if timestamp != i or not 0 < size <= 512 * 256:
            raise ValueError(f"Invalid AV1 frame {i}")
        pos += 12 + size
    if pos != len(encoded):
        raise ValueError("Incomplete AV1 movie")
    return encoded


def music(data, tmp):
    # Use a seekable source so the MP3 decoder can honor padding metadata.
    path = tmp / "track.mp3"
    path.write_bytes(data)
    return subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-i",
            path,
            "-map",
            "0:a:0",
            "-map_metadata",
            "-1",
            "-bitexact",
            "-c:a",
            "libopus",
            "-ac",
            "2",
            "-b:a",
            "96k",
            "-vbr",
            "constrained",
            "-f",
            "opus",
            "pipe:1",
        ]
    )


class Compact:
    def __init__(self, helper: Path, tmp: Path):
        self.scenery = ctypes.CDLL(str(helper.resolve())).scenery
        self.tmp = tmp
        self.changed = 0

    def texture(self, data):
        magic, w, h, alpha = struct.unpack_from("<4sIII", data)
        if magic != b"AWP1" or alpha:
            return data
        output = ctypes.create_string_buffer(len(data))
        n = self.scenery(data[16:], len(data) - 16, w, h, output)
        if n < 0:
            raise ValueError("WebP verification failed")
        if not n:
            return data
        self.changed += 1
        return data[:16] + output[:n]

    def pack(self, original):
        result = io.BytesIO()
        with ZipFile(io.BytesIO(original)) as src, ZipFile(result, "w") as dst:
            for item in src.infolist():
                name = item.filename.lower()
                data = src.read(item)
                method = item.compress_type
                if name.startswith("textures/") and name.endswith(".ftx"):
                    data = self.texture(data)
                elif name.endswith(".roq"):
                    print("Encoding", name, flush=True)
                    data = movie(data, self.tmp)
                    method = ZIP_STORED
                elif name.endswith(".mp3"):
                    if len(data) != 12 or data[:4] != b"AMP1":
                        raise ValueError(name)
                    data = b"AMP2" + data[4:8]
                dst.writestr(ZipInfo(item.filename), data, compress_type=method)
        return result.getvalue()
