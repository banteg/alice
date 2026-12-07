"""Audit a media-free installation and replay it after moving it away from the build."""

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playtest import ROOT


def check_dependencies(binary):
    """Reject Homebrew, build-tree and missing rpath dependencies on macOS."""
    listing = subprocess.check_output(["otool", "-L", binary], text=True)
    for line in listing.splitlines()[1:]:
        name = line.strip().split(" (compatibility version", 1)[0]
        if name.startswith(("/usr/lib/", "/System/Library/")):
            continue
        if binary.suffix == ".dylib" and name == "@rpath/" + binary.name:
            continue  # The module's own install name.
        raise ValueError(f"{binary.name} depends on {name}")


def audit(directory):
    if sys.platform == "darwin":
        names = ["alice", "libgame.dylib", "libclient.dylib"]
    elif sys.platform == "win32":
        names = ["alice.exe", "libgame.dll", "libclient.dll"]
    else:
        names = ["alice", "libgame.so", "libclient.so"]
    files = {f"bin/{name}" for name in names}
    files.update(f"share/alice/LICENSE-{lib}.txt" for lib in ("sdl3", "sdl3_mixer"))
    actual = set()
    for path in directory.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"Unexpected symlink in install: {path}")
        if path.is_file():
            actual.add(path.relative_to(directory).as_posix())
    if actual != files:
        raise ValueError(f"Unexpected install contents: {sorted(actual ^ files)}")
    if sys.platform == "darwin":
        for name in names:
            check_dependencies(directory / "bin" / name)
    return Path("bin") / names[0]


def exercise(directory, executable, out):
    with tempfile.TemporaryDirectory() as stage:
        target = Path(stage) / "Alice Native"
        shutil.copytree(directory, target)
        subprocess.run(
            [
                sys.executable,
                ROOT / "tools/session.py",
                "--binary",
                target / executable,
                "--out",
                out.resolve(),
            ],
            cwd=stage,
            check=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "build/relocated")
    args = parser.parse_args()
    exercise(args.directory, audit(args.directory), args.out)
