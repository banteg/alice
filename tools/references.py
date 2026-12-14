"""Prepare private, hash-checked Alice references without running installers."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
PINS = json.loads((ROOT / "tests/fixtures/media.json").read_text())
ARCHIVES = {
    "disc-2000": [
        (
            "alice_disc1.iso",
            "https://archive.org/download/alice_disc1/alice_disc1.iso",
            "8f1fcf35e360a32718352fcb1e3cde182beeb974978bfefcfca6ce4ed846e341",
        ),
        (
            "alice_disc2.zip",
            "https://archive.org/download/americanmcgeesaliceusa/American%20McGee%27s%20Alice%20%28USA%29%20%28Disc%202%29.zip",
            "8614f517f3609b199d5113d1b33f5e663c7ffde593b14cc3eab4aa3fc0579d82",
        ),
    ],
    "win-2011": [
        (
            "Alice1_2011_vanilla.7z",
            "https://archive.org/download/alice_202106/Alice1_2011_vanilla.7z",
            "b253bb2c9c875f1838a711d0fe4f12f4bc2c6207db3baae6431af962eca8705d",
        )
    ],
}


def digest(path, expected):
    with path.open("rb") as f:
        actual = hashlib.file_digest(f, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"{path}: expected {expected}, found {actual}")


def archive(cache, spec, fetch):
    name, url, expected = spec
    path = cache / name
    if path.is_file():
        digest(path, expected)
        return path
    if not fetch:
        raise FileNotFoundError(f"place {name} in {cache} or use --fetch")
    cache.mkdir(exist_ok=True, parents=True)
    part = cache / (name + ".part")
    subprocess.run(
        ["curl", "-fL", "--retry", "5", "--continue-at", "-", "--output", part, url],
        check=True,
    )
    digest(part, expected)
    part.rename(path)
    return path


def check(root, build):
    pins = PINS[build]
    for name, pin in pins.items():
        path = root / name
        if path.stat().st_size != pin["bytes"]:
            raise ValueError(f"unexpected length for {path}")
        digest(path, pin["sha256"])
    print(f"{build}: verified {len(pins)} files", flush=True)


def unpack(path, out, *members):
    exe = shutil.which("7zz") or shutil.which("7z")
    if not exe:
        raise FileNotFoundError("7-Zip required for disc and rerelease extraction")
    subprocess.run(
        [exe, "x", "-y", f"-o{out}", path, *members],
        check=True,
        stdout=subprocess.DEVNULL,
    )


def disc2_iso(path, iso):
    with ZipFile(path) as z, iso.open("xb") as dst:
        [track] = [n for n in z.namelist() if n.lower().endswith(".bin")]
        with z.open(track) as src:
            while block := src.read(2352):
                if (
                    len(block) != 2352
                    or block[15] != 1
                    or block[:12] != b"\0" + b"\xff" * 10 + b"\0"
                ):
                    raise ValueError("expected Mode 1 CD sector")
                dst.write(block[16:2064])


def prepare(build, refs, cache, fetch):
    target = refs / build
    if target.exists():
        check(target, build)
        return
    inputs = [archive(cache, x, fetch) for x in ARCHIVES[build]]
    refs.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=refs) as tmp:
        tmp = Path(tmp)
        tree = tmp / "stage"
        if build == "disc-2000":
            unpack(inputs[0], tree, "base/*.pk3")
            iso = tmp / "disc2.iso"
            disc2_iso(inputs[1], iso)
            unpack(iso, tree, "base/Pak2.pk3", "base/Pak3.pk3", "base/pak4_english.pk3")
            for n in [2, 3]:
                (tree / f"base/Pak{n}.pk3").rename(tree / f"base/pak{n}.pk3")
        else:
            unpack(inputs[0], tmp, "Alice1/bin/base")
            tree = tmp / "Alice1"
        check(tree, build)
        tree.rename(target)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["prepare", "check"])
    p.add_argument("--fetch", action="store_true", help="download missing archives")
    p.add_argument("--cache", type=Path, default=LOCAL / "downloads")
    p.add_argument("--refs", type=Path, default=LOCAL / "refs")
    p.add_argument("--build", choices=ARCHIVES, action="append")
    a = p.parse_args()
    for build in a.build or ARCHIVES:
        if a.command == "prepare":
            prepare(build, a.refs, a.cache, a.fetch)
        else:
            check(a.refs / build, build)


if __name__ == "__main__":
    main()
