"""Stage only the recovered movement code needed for the native harness."""

import argparse
from pathlib import Path

from probe_pmove import SOURCES, adjust, verify

MATH = {
    "fgame/q_math.c": "5faf652dc7afdd9a21f4190b1b025fcb2708b2dbdc4c139f2b06a0eb9e604820",
    "fgame/q_mathsys.c": "ce6f7b4bfcd7104ce48dcc8b4549de5463ae7965bb5672c66aa706f229a3602e",
}


def stage(source, out):
    files = {
        Path(key).name: verify((source / "src" / key).read_bytes(), digest, key)
        for key, digest in (SOURCES | MATH).items()
    }
    files["pmove_2000.c"] = adjust(files["bg_pmove.c"])
    files["pmove_2011.c"] = files.pop("bg_pmove.c")
    # Isolate the needed portable definitions. The rest of this unit contains
    # naked x86 assembly. These line ranges are valid only for the pinned hash.
    lines = files.pop("q_math.c").splitlines(keepends=True)
    ranges = [
        (1, 18),  # includes and vec3_origin
        (727, 744),  # ProjectPointOnPlane
        (1059, 1081),  # VectorCompare and VectorNormalize
        (1098, 1116),  # VectorNormalize2
        (1152, 1160),  # CrossProduct and VectorLength
    ]
    files["movement_math.c"] = b"\n".join(
        f'#line {lo} "q_math.c"\n'.encode() + b"".join(lines[lo - 1 : hi])
        for lo, hi in ranges
    )
    out.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (out / name).write_bytes(data)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    stage(args.source, args.out)
