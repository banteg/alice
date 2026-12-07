"""Play the two pinned 2000 retail recording sets through the native client."""

import argparse
import csv
import hashlib
import struct
import subprocess
import tempfile
import wave
from concurrent.futures import ThreadPoolExecutor
from itertools import zip_longest
from pathlib import Path
from zipfile import ZipFile

from playtest import MAPS, MEDIA, ROOT, snapshots
from session import require, vector

SETS = {
    "easy": (47, "e56f052925adc631bdb6ad814f8616502d0d369339c102df0ad56e748290d8f3"),
    "nightmare": (
        58,
        "984b6f6be0404d2aeb7667fe4ef552b14ff4ea7e5d657cf0142617f360671a10",
    ),
}
FIELDS = ("recording", "states", "snapshots", "maps", "audio_frames", "capture_frame")
SAMPLES = (30, 90, 150)
ARCHIVES = ROOT / ".local/recordings"


def expected(data):
    """Read only the framing, server-info names and uncompressed snapshot headers."""
    pos = 0
    result, maps = [], []
    while pos + 8 <= len(data):
        seq, size = struct.unpack_from("<ii", data, pos)
        pos += 8
        if (seq, size) == (-1, -1):
            require(pos == len(data) and maps, "Empty recording or trailing data")
            return result, maps
        require(0 < size <= 49152 and pos + size <= len(data), "Bad packet size")
        pkt = data[pos : pos + size]
        pos += size
        if pkt[0] == 2:  # svc_gamestate, sequence, svc_configstring, CS_SERVERINFO
            require(pkt[5:8] == b"\x03\0\0", "Missing initial server info")
            info = pkt[8 : pkt.index(0, 8)]
            _, sep, value = info.partition(b"\\mapname\\")
            name = value.partition(b"\\")[0].decode("ascii")
            require(sep and name.split("$")[0] in MAPS, f"Invalid map name {name}")
            maps.append(name)
            result.append(f"DEMO state {seq} maps/{name}.bsp")
            continue
        offset = 0
        while pkt[offset : offset + 1] == b"\x05":  # svc_serverCommand
            offset = pkt.index(0, offset + 5) + 1
        require(maps and pkt[offset : offset + 1] == b"\x07", "Expected svc_snapshot")
        require(offset + 13 <= size, "Truncated snapshot")
        # Skip opcode and reliable command acknowledgement.
        time, residual, delta, flags = struct.unpack_from("<iBBB", pkt, offset + 5)
        base = seq - delta if delta else -1
        result.append(f"DEMO snap {seq} {time} {residual} {base} {flags}")
    raise ValueError("Missing demo terminator")


def compare(text, name, packets):
    observed = [line for line in text.splitlines() if line.startswith("DEMO ")]
    for i, (want, got) in enumerate(
        zip_longest([*packets, f"DEMO end {name}"], observed), start=1
    ):
        require(want == got, f"{name} packet {i}: expected {want}, got {got}")
    for marker in (
        "FATAL:",
        "ERROR:",
        "AddressSanitizer:",
        "runtime error:",
        "truncated",
        "Delta from invalid",
        "Delta frame too old",
        "Delta parseEntitiesNum too old",
        "Audio decode failed",
        "Audio play failed",
    ):
        require(marker not in text, f"{name}: {marker}")
    require(
        "----- CL_Shutdown" in text and "NATIVE GL " in text, "Incomplete client run"
    )
    rows = [r for r in snapshots(text) if r["valid"] == "1" and r["client"] == "8"]
    require(
        rows and all(r["server"] == "0" for r in rows), "Expected client-only playback"
    )
    for row in rows:
        vector(row)
        vector(row, "angles")


def choose_frame(profile, image):
    # Some scenes open with a solid white or black fade. A short recording
    # can also finish before the last capture is due.
    candidates = []
    for frame in SAMPLES:
        path = profile / f"{frame}.png"
        if not path.exists():
            continue
        data = path.read_bytes()
        require(
            data.startswith(
                b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">II", 480, 360)
            )
            and data.endswith(b"\0\0\0\0IEND\xaeB\x60\x82"),
            f"Invalid capture at frame {frame}",
        )
        if len(data) > 4096:
            candidates.append((len(data), frame, path))
    require(candidates, "Missing detailed video frame")
    _, frame, path = max(candidates)
    path.replace(image)
    return frame


def play(binary, media, out, name, data):
    packets, maps = expected(data)
    log, image = out / f"{name}.log", out / f"{name}.png"
    image.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        profile = Path(tmp)
        demos = profile / "base/demos"
        demos.mkdir(parents=True)
        (demos / f"{name}.dm3").write_bytes(data)
        script = profile / "frame.txt"
        script.write_text(
            "".join(f"{n} capture {profile / f'{n}.png'}\n" for n in SAMPLES)
        )
        mix = profile / "output.wav"
        args = [
            binary,
            "--data",
            media,
            "--profile",
            profile,
            "--hidden",
            "--size",
            "480x360",
            "--frames",
            str(4 * len(packets) + 1200),
            "--step",
            "50",
            "--script",
            script,
            "--audio-dump",
            mix,
            "+set",
            "r_mode",
            "0",
            "+set",
            "s_initsound",
            "1",
            "+set",
            "nextdemo",
            "quit",
            "+demo",
            name,
        ]
        with log.open("wb") as f:
            proc = subprocess.run(
                args, stdout=f, stderr=subprocess.STDOUT, timeout=300, check=False
            )
        require(proc.returncode == 0, f"exit {proc.returncode}, see {log}")
        text = log.read_text(errors="replace")
        compare(text, name, packets)
        frame = choose_frame(profile, image)
        with wave.open(str(mix)) as wav:
            frames = wav.getnframes()
            require(
                (wav.getnchannels(), wav.getframerate(), wav.getsampwidth())
                == (2, 48000, 2)
                and frames > 0
                and f"bytes={frames * 4}\n" in text,
                "Missing or incomplete mixer output",
            )
    return name, len(maps), len(packets) - len(maps), ",".join(maps), frames, frame


def sources(directory, selected):
    for group, (count, digest) in SETS.items():
        names = [f"{group}{n}" for n in range(1, count + 1)]
        if selected and not selected.intersection(names):
            continue
        archive = directory / f"{group}.zip"
        with archive.open("rb") as stream:
            require(
                hashlib.file_digest(stream, "sha256").hexdigest() == digest,
                f"Wrong recording archive: {archive}",
            )
            with ZipFile(stream) as z:
                for name in names:
                    if not selected or name in selected:
                        yield name, z.read(f"{name}.dm3")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "names", nargs="*", help="e.g. easy1 nightmare42 (default: all 105)"
    )
    parser.add_argument("--edition", choices=MEDIA, default="disc-2000")
    parser.add_argument("--binary", type=Path, default=ROOT / "build/port/alice")
    parser.add_argument("--archives", type=Path, default=ARCHIVES)
    parser.add_argument("--out", type=Path, default=ROOT / "build/recordings")
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    selected = set(args.names)
    available = {
        f"{group}{i}" for group, (count, _) in SETS.items() for i in range(1, count + 1)
    }
    if selected - available or len(selected) != len(args.names) or args.jobs < 1:
        parser.error("Choose unique recording names and at least one worker.")
    out = args.out.resolve() / args.edition
    out.mkdir(parents=True, exist_ok=True)
    media = ROOT / ".local/refs" / MEDIA[args.edition]
    cases = list(sources(args.archives, selected))

    def run(case):
        name, data = case
        try:
            return play(args.binary.resolve(), media, out, name, data)
        except (
            ValueError,
            OSError,
            subprocess.SubprocessError,
            wave.Error,
            EOFError,
        ) as err:
            print("FAIL", name, err, flush=True)
            return None

    results = []
    with (
        (out / "results.tsv").open("w", newline="") as f,
        ThreadPoolExecutor(args.jobs) as pool,
    ):
        table = csv.writer(f, delimiter="\t", lineterminator="\n")
        table.writerow(FIELDS)
        for row in pool.map(run, cases):
            if row:
                results.append(row)
                table.writerow(row)
                f.flush()
                print("PASS", *row[:4], flush=True)
    if len(results) != len(cases):
        raise SystemExit(f"{len(cases) - len(results)} of {len(cases)} failed")
    played = {m.split("$")[0] for row in results for m in row[3].split(",")}
    print(
        f"{len(results)} recordings, {sum(r[1] for r in results)} gamestates, "
        f"{sum(r[2] for r in results)} snapshots, {len(played)} maps"
    )
    if not selected:
        require(played == set(MAPS), "Missing campaign maps")


if __name__ == "__main__":
    main()
