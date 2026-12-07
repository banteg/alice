"""Observe the native limiter using the SDL monotonic clock and a fixed replay."""

import argparse
import re
import subprocess
import tempfile
from itertools import groupby
from pathlib import Path

from control import BINARY
from playtest import MEDIA, ROOT
from session import require


def pacing(binary, media, out, step):
    out.mkdir(parents=True, exist_ok=True)
    path = out / ("fixed.log" if step else "realtime.log")
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        script = Path(tmp) / "events.txt"
        script.write_text("45 cmd set com_maxfps 30\n90 cmd set com_maxfps 0\n")
        args = [
            binary,
            "--hidden",
            "--profile",
            tmp,
            "--data",
            media,
            "--size",
            "640x480",
            "--frames",
            "100",
            "--script",
            script,
            "+set",
            "s_initsound",
            "0",
            "+set",
            "r_mode",
            "0",
            "+map",
            "gvillage",
        ]
        if step:
            args[1:1] = ["--step", str(step)]
        with path.open("wb") as f:
            subprocess.run(
                args, check=True, stdout=f, stderr=subprocess.STDOUT, timeout=90
            )
    log = path.read_text(errors="replace")
    require(
        "NATIVE frame=100 " in log and "----- CL_Shutdown" in log,
        f"Incomplete run: {path}",
    )
    samples = [
        tuple(map(int, sample))
        for sample in re.findall(
            r"^PACE fps=(\d+) time=(\d+) wait=(\d+)$", log, re.MULTILINE
        )
    ]
    if step:
        require(not samples, "Fixed clocks should never wait for wall time")
        return
    groups = [(rate, list(rows)) for rate, rows in groupby(samples, lambda row: row[0])]
    require(
        [(rate, len(rows)) for rate, rows in groups] == [(85, 45), (30, 45), (0, 10)],
        "Unexpected rate changes",
    )
    for rate, rows in groups:
        if not rate:
            require(
                not any(wait for _, _, wait in rows),
                "Uncapped frames requested a delay",
            )
            continue
        elapsed = (rows[-1][1] - rows[0][1]) / 1e9
        # Slower machines can miss deadlines. The cap is an upper bound.
        require(elapsed + 0.002 >= (len(rows) - 1) / rate, f"Exceeded {rate} fps")
        require(
            all(0 <= wait <= 1e9 / rate + 1 for _, _, wait in rows),
            "Out-of-range delay",
        )
        print(
            f"  {rate} fps cap, {elapsed:.3f} s, {sum(r[2] > 0 for r in rows)} sleeps"
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--edition", choices=MEDIA)
    p.add_argument("--out", type=Path, default=ROOT / "build/pacing")
    args = p.parse_args()
    for edition in [args.edition] if args.edition else MEDIA:
        for step in (0, 7):
            pacing(
                args.binary,
                ROOT / ".local/refs" / MEDIA[edition],
                args.out.resolve() / edition,
                step,
            )
        print(f"PASS {edition} real-time caps, uncapped frames and fixed replay")


if __name__ == "__main__":
    main()
