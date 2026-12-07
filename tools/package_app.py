"""Build a Finder application and a local release zip from the audited static install."""

import argparse
import os
import plistlib
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from verify_install import (
    APP_BINARY,
    APP_FILES,
    APP_ID,
    APP_MODULES,
    ROOT,
    audit,
    audit_app,
    check_files,
)


def icon(stage, output):
    source = ROOT / "native/macos/Alice.svg"
    icons = stage / "Alice.iconset"
    icons.mkdir()
    for size in (16, 32, 128, 256, 512):
        for scale, suffix in ((1, ""), (2, "@2x")):
            png = icons / f"icon_{size}x{size}{suffix}.png"
            subprocess.run(
                ["rsvg-convert", "-w", str(size * scale), "-o", png, source],
                check=True,
            )
    subprocess.run(["iconutil", "-c", "icns", icons, "-o", output], check=True)


def sign(path):
    # Local ad-hoc signature, independent of any developer identity or keychain.
    subprocess.run(
        ["codesign", "--force", "--sign", "-", "--timestamp=none", path], check=True
    )


def bundle(install, stage):
    executable = install / audit(install, "darwin")
    build = subprocess.check_output(["otool", "-l", executable], text=True)
    minimum = re.search(r"^\s+minos ([0-9.]+)$", build, re.MULTILINE)
    if not minimum:
        raise ValueError("Missing macOS deployment target")
    app = stage / "Alice.app"
    resources = app / "Contents/Resources"
    resources.mkdir(parents=True)
    (app / APP_BINARY).parent.mkdir()
    (app / "Contents/Frameworks").mkdir()
    shutil.copy(executable, app / APP_BINARY)
    for relative in APP_MODULES:
        module = app / relative
        shutil.copy(install / "bin" / module.name, module)
        sign(module)
    for name in ("sdl3", "sdl3_mixer"):
        shutil.copy(install / f"share/alice/LICENSE-{name}.txt", resources)
    icon(stage, resources / "Alice.icns")
    info = {
        "CFBundleDevelopmentRegion": "en",
        "CFBundleDisplayName": "Alice",
        "CFBundleExecutable": APP_BINARY.name,
        "CFBundleIdentifier": APP_ID,
        "CFBundleIconFile": "Alice.icns",
        "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleName": "Alice",
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": "0.1.0",
        "CFBundleVersion": "1",
        "LSApplicationCategoryType": "public.app-category.games",
        "LSMinimumSystemVersion": minimum[1],
        "NSHighResolutionCapable": True,
    }
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
    sign(app)
    audit_app(app)
    return app


def package(install, out):
    if not shutil.which("rsvg-convert"):
        raise SystemExit(
            "Install librsvg to build the Mac icon (brew install librsvg)."
        )
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        stage = Path(tmp)
        app = bundle(install, stage)
        archive = stage / "Alice-macOS.zip"
        with ZipFile(archive, "w", compression=ZIP_DEFLATED) as z:
            for name in sorted(APP_FILES):
                z.write(app / name, f"{app.name}/{name}")
        dest = out / app.name
        if dest.exists():
            # Never remove an unrelated application or a bundle containing user files.
            check_files(dest, APP_FILES)
            if (
                plistlib.loads((dest / "Contents/Info.plist").read_bytes()).get(
                    "CFBundleIdentifier"
                )
                != APP_ID
            ):
                raise ValueError(f"Unrelated application at {dest}")
            dest.rename(stage / "old.app")
        app.rename(dest)
        os.replace(archive, out / archive.name)
        print(f"Built {dest} and {out / archive.name}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("install", type=Path)
    p.add_argument("--out", type=Path, default=ROOT / "build")
    args = p.parse_args()
    package(args.install.resolve(), args.out.resolve())
