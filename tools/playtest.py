"""Load retail maps in fresh native processes and validate live snapshots."""

import argparse
import json
import math
import os
import re
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from workspace import ROOT

MEDIA = {"win-2011": "win-2011/bin", "disc-2000": "disc-2000"}
STATUS = ROOT / "progress/status.json"
MAPS = json.loads((ROOT / "progress/scope.json").read_text())["maps"]

FAILURES = (
    "ERROR:",
    "FATAL:",
    "Error while loading",
    "Audio decode failed",
    "Audio play failed",
    "AddressSanitizer:",
    "runtime error:",
)


def check_parser(description, output, binary):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--binary", type=Path, default=binary)
    parser.add_argument("--edition", choices=MEDIA)
    parser.add_argument("--out", type=Path, default=ROOT / "build" / output)
    return parser


def editions(args):
    for edition in [args.edition] if args.edition else MEDIA:
        out = args.out.resolve() / edition
        out.mkdir(parents=True, exist_ok=True)
        yield edition, ROOT / ".local/refs" / MEDIA[edition], out


@contextmanager
def temporary_profile(out=None):
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        yield Path(tmp)


def check_errors(text, source):
    for marker in FAILURES:
        if marker in text:
            raise ValueError(f"{marker} in {source}")


def snapshots(log):
    return [
        dict(word.split("=", 1) for word in line.split()[1:])
        for line in log.splitlines()
        if line.startswith("NATIVE frame=")
    ]


def check_run(log, frames, *, source="native log"):
    """Check the host lifecycle even when the session ends outside gameplay."""
    check_errors(log, source)
    if "NATIVE GL " not in log or "--- Common Initialization Complete ---" not in log:
        raise ValueError("Did not finish initialization")
    samples = snapshots(log)
    if (
        len(samples) < 2
        or int(samples[-1]["frame"]) != frames
        or "----- CL_Shutdown" not in log
    ):
        raise ValueError("Did not complete the requested frames and shut down")
    return samples


def check(log, name, frames, *, source="native log"):
    samples = check_run(log, frames, source=source)
    for row in samples[-2:]:
        if (row["client"], row["server"], row["valid"]) != ("8", "2", "1"):
            raise ValueError("Missing active client, running server or valid snapshot")
        if (
            row["map"] != f"maps/{name}.bsp"
            or int(row["health"]) <= 0
            or int(row["entities"]) <= 1
        ):
            raise ValueError(f"Unexpected map or player state {row}")
        for field in ("origin", "angles"):
            vector = row[field].split(",")
            if len(vector) != 3 or not all(math.isfinite(float(x)) for x in vector):
                raise ValueError(f"Invalid {field}")
    if int(samples[-1]["time"]) <= int(samples[-2]["time"]):
        raise ValueError("Server snapshots stopped advancing")
    return samples[-1]


def record(edition, name, passed):
    # Re-read so the dashboard can be edited while a sweep runs.
    raw = STATUS.read_text()
    loaded = json.loads(raw)["loaded"]
    if passed and name not in loaded[edition]:
        loaded[edition].append(name)
    if not passed and name in loaded[edition]:
        loaded[edition].remove(name)
    loaded[edition].sort()
    line = '  "loaded": ' + json.dumps(loaded, separators=(",", ":")) + ","
    updated, count = re.subn(r'^  "loaded": .*,$', line, raw, flags=re.MULTILINE)
    if count != 1:
        raise ValueError("Missing loaded map field")
    if updated != raw:
        tmp = STATUS.with_suffix(".tmp")
        tmp.write_text(updated)
        os.replace(tmp, STATUS)


def run(args, media, out, name):
    log = out / f"{name}.log"
    image = out / f"{name}.png"
    image.unlink(missing_ok=True)
    with temporary_profile(out) as profile, log.open("wb") as f:
        cmd = [
            str(args.binary),
            "--data",
            str(media),
            "--profile",
            profile,
            "--hidden",
            "--frames",
            str(args.frames),
            # G_InitGame also seeds the simulation from Com_Milliseconds.
            # fixedtime alone left that clock tied to the real loading time.
            "--step",
            "33",
            "--size",
            args.size,
            "--capture",
            str(image),
            "+set",
            "s_initsound",
            "0",
            "+set",
            "r_mode",
            "0",
            "+set",
            "r_fullscreen",
            "0",
            "+map",
            name,
        ]
        proc = subprocess.run(
            cmd, stdout=f, stderr=subprocess.STDOUT, timeout=args.timeout, check=False
        )
    if proc.returncode:
        raise ValueError(f"exit {proc.returncode} (see {log})")
    row = check(log.read_text(errors="replace"), name, args.frames)
    if not image.is_file() or not image.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Missing framebuffer capture")
    return f"{row['time']} ms, {row['entities']} entities, {row['health']} health"


def main():
    p = check_parser(__doc__, "evidence", ROOT / "build/port/alice")
    p.add_argument("maps", nargs="*")
    p.add_argument("--all", action="store_true")
    p.add_argument(
        "--record", action="store_true", help="Update only the checked map observations"
    )
    p.add_argument("--frames", type=int, default=120)
    p.add_argument("--size", default="800x600")
    p.add_argument("--timeout", type=int, default=120)
    args = p.parse_args()
    names = MAPS if args.all else args.maps or ["gvillage"]
    if set(names) - set(MAPS) or args.frames < 90 or (args.all and args.maps):
        p.error("Choose retail maps or --all and allow at least 90 frames.")
    failures = []
    for edition, media, out in editions(args):
        for name in names:
            try:
                result = run(args, media, out, name)
                passed = True
            except (ValueError, subprocess.TimeoutExpired) as e:
                result = str(e)
                failures.append((edition, name))
                passed = False
            if args.record:
                record(edition, name, passed)
            print("PASS" if passed else "FAIL", edition, name, result, flush=True)
    if failures:
        raise SystemExit(f"{len(failures)} failed map launches")


if __name__ == "__main__":
    main()
