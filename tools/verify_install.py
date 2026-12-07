"""Audit a media-free installation and replay it after moving it away from the build."""

import argparse
import re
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


WINDOWS_LIBS = {
    name + ".dll"
    for name in [
        "advapi32",
        "gdi32",
        "imm32",
        "kernel32",
        "msvcrt",
        "ole32",
        "oleaut32",
        "opengl32",
        "setupapi",
        "shell32",
        "user32",
        "version",
        "winmm",
    ]
}


def check_windows(binary, entry):
    listing = subprocess.check_output(
        ["llvm-readobj", "--coff-imports", "--coff-exports", binary], text=True
    )
    if "Format: COFF-x86-64" not in listing:
        raise ValueError(f"Expected x64 binary: {binary}")
    imports = set(re.findall(r"^Import \{\n  Name: (.+)$", listing, re.MULTILINE))
    if not imports:
        raise ValueError(f"Missing import table: {binary}")
    for name in imports:
        if name.lower() not in WINDOWS_LIBS and not re.fullmatch(
            r"api-ms-win-crt-[a-z0-9-]+\.dll", name.lower()
        ):
            raise ValueError(f"{binary.name} depends on {name}")
    if entry and f"  Name: {entry}\n" not in listing.partition("Export {")[2]:
        raise ValueError(f"{binary.name} does not export {entry}")
    print(f"{binary.name} · x64 · {len(imports)} system imports · {entry or 'host'}")


def audit(directory, platform=sys.platform):
    if platform == "darwin":
        names = ["alice", "libgame.dylib", "libclient.dylib"]
    elif platform == "win32":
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
    if platform == "darwin":
        for name in names:
            check_dependencies(directory / "bin" / name)
    if platform == "win32":
        for name, entry in zip(names, (None, "GetGameAPI", "GetCGameAPI"), strict=True):
            check_windows(directory / "bin" / name, entry)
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
    parser.add_argument(
        "--windows",
        action="store_true",
        help="Inspect Win64 imports and exports without executing",
    )
    args = parser.parse_args()
    if args.windows:
        audit(args.directory, "win32")
    else:
        exercise(args.directory, audit(args.directory), args.out)
