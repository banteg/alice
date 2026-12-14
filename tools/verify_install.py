"""Audit a media-free installation and replay it after moving it away from the build."""

import argparse
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

from workspace import ROOT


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


def check_files(directory, files):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError(f"Invalid install root: {directory}")
    actual = set()
    for path in directory.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"Unexpected symlink in install: {path}")
        if path.is_file():
            actual.add(path.relative_to(directory).as_posix())
    if actual != set(files):
        raise ValueError(f"Unexpected install contents: {sorted(actual ^ set(files))}")


def audit(directory, platform=sys.platform):
    if platform == "darwin":
        names = ["alice", "libgame.dylib", "libclient.dylib"]
    elif platform == "win32":
        names = ["alice.exe", "libgame.dll", "libclient.dll"]
    else:
        names = ["alice", "libgame.so", "libclient.so"]
    files = {f"bin/{name}" for name in names}
    files.update(f"share/alice/LICENSE-{lib}.txt" for lib in ("sdl3", "sdl3_mixer"))
    check_files(directory, files)
    if platform == "darwin":
        for name in names:
            check_dependencies(directory / "bin" / name)
    if platform == "win32":
        for name, entry in zip(names, (None, "GetGameAPI", "GetCGameAPI"), strict=True):
            check_windows(directory / "bin" / name, entry)
    return Path("bin") / names[0]


APP_ID = "dev.banteg.alice"
APP_BINARY = Path("Contents/MacOS/Alice")
APP_MODULES = {
    "Contents/Frameworks/libgame.dylib": "_GetGameAPI",
    "Contents/Frameworks/libclient.dylib": "_GetCGameAPI",
}
APP_FILES = {
    str(APP_BINARY),
    *APP_MODULES,
    "Contents/Info.plist",
    "Contents/Resources/Alice.icns",
    "Contents/Resources/LICENSE-sdl3.txt",
    "Contents/Resources/LICENSE-sdl3_mixer.txt",
    "Contents/_CodeSignature/CodeResources",
}


def audit_app(directory):
    check_files(directory, APP_FILES)
    info = plistlib.loads((directory / "Contents/Info.plist").read_bytes())
    if (
        info.get("CFBundleExecutable") != APP_BINARY.name
        or info.get("CFBundlePackageType") != "APPL"
        or info.get("CFBundleIdentifier") != APP_ID
        or info.get("CFBundleIconFile") != "Alice.icns"
    ):
        raise ValueError("Invalid Alice application metadata")
    for path in (APP_BINARY, *APP_MODULES):
        binary = directory / path
        check_dependencies(binary)
        if path in APP_MODULES:
            exports = subprocess.check_output(["nm", "-gjU", binary], text=True)
            if APP_MODULES[path] not in exports.splitlines():
                raise ValueError(f"Missing {APP_MODULES[path]} in {binary}")
    subprocess.run(
        ["codesign", "--verify", "--deep", "--strict", directory], check=True
    )
    return APP_BINARY


def check_app_archive(archive, out):
    # Inspect the archive before extracting it. A normal zip extraction should
    # preserve the Mach-O modes, the signature and every sealed resource.
    with ZipFile(archive) as z:
        if sorted(z.namelist()) != sorted(f"Alice.app/{name}" for name in APP_FILES):
            raise ValueError("Unexpected Mac archive contents")
    with tempfile.TemporaryDirectory() as stage:
        target = Path(stage) / "Alice Native – test"
        subprocess.run(["ditto", "-x", "-k", archive, target], check=True)
        app = target / "Alice.app"
        executable = audit_app(app)
        run_sessions(app / executable, out, Path(stage))
        subprocess.run(
            [
                sys.executable,
                ROOT / "tools/profiles.py",
                "--binary",
                app / executable,
                "--out",
                out.resolve() / "profiles",
            ],
            cwd=stage,
            check=True,
        )
        audit_app(app)  # Confirm that playing did not modify the bundle.


def run_sessions(binary, out, cwd):
    subprocess.run(
        [
            sys.executable,
            ROOT / "tools/session.py",
            "--binary",
            binary,
            "--out",
            out.resolve(),
        ],
        cwd=cwd,
        check=True,
    )


def exercise(directory, executable, out):
    with tempfile.TemporaryDirectory() as stage:
        target = Path(stage) / "Alice Native"
        shutil.copytree(directory, target)
        run_sessions(target / executable, out, stage)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "build/relocated")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--app-zip",
        action="store_true",
        help="Extract, audit and play a Mac release zip",
    )
    modes.add_argument(
        "--windows",
        action="store_true",
        help="Inspect Win64 imports and exports without executing",
    )
    args = parser.parse_args()
    if args.windows:
        audit(args.directory, "win32")
    elif args.app_zip:
        check_app_archive(args.directory.resolve(), args.out)
    else:
        exercise(args.directory, audit(args.directory), args.out)
