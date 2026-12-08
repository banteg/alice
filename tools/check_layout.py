"""Check the x86 replay offsets using a compile-only Win32 object."""

import argparse
import os
import struct
import subprocess
import tempfile
from pathlib import Path

from probe_pmove import ROOT, sections

# Array order documented in movement_layout.c. The x86 harness uses only these
# offsets and constants, independent of the host compiler's pointer width.
EXPECTED = (
    1048,
    224,
    60,
    0,
    4,
    24,
    36,
    48,
    52,
    68,
    72,
    172,
    176,
    0,
    4,
    18,
    19,
    24,
    208,
    212,
    216,
    0,
    4,
    8,
    12,
    24,
    40,
    48,
    52,
    33619969,
    1023,
    1022,
    32,
    58,
    800,
    12,
    16,
    76,
    80,
    84,
    36,
    168,
    172,
    0,
    1,
    2,
    1,
)


def check(cl, headers, sdk):
    env = {**os.environ, "MSVC_VER": "msvc6.3"}
    if sdk:
        env.update(
            MSVC_VER="msvc9",
            CRIMSON_MSVC_ROOT=str(sdk.resolve() / "VC"),
            CRIMSON_MATCH_INCLUDE_OVERLAY=str(sdk.resolve() / "WinSDK/Include"),
        )
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as tmp:
        obj = Path(tmp) / "layout.obj"

        def win(path):
            return "Z:" + str(path.resolve()).replace("/", "\\")

        subprocess.run(
            [
                cl.resolve(),
                "/c",
                "/O2",
                "/I" + win(headers),
                "/Fo" + win(obj),
                win(ROOT / "tools/movement_layout.c"),
            ],
            cwd=tmp,
            env=env,
            check=True,
        )
        data = obj.read_bytes()
    count = struct.unpack_from("<H", data, 2)[0]
    [raw] = [
        b for name, _, b, _, _ in sections(data, 20, count) if name == b".data" and b
    ]
    values = struct.unpack(f"<{len(EXPECTED)}I", raw)
    if values != EXPECTED:
        raise ValueError(f"{env['MSVC_VER']} replay ABI changed: {values}")
    print(env["MSVC_VER"], "verified", len(values), "layout values")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cl", type=Path, default=ROOT.parent / "crimson/tools/match/cl.sh")
    p.add_argument("--headers", type=Path, default=ROOT / "build/native/recovered")
    p.add_argument("--vc9", type=Path)
    args = p.parse_args()
    check(args.cl, args.headers, args.vc9)
