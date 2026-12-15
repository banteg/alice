"""Reassemble the private English stream as a seekable, local web ZIP."""

import argparse
import hashlib
import json
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from stream_pack import ROOT, english

PREFIX = "Alice-Web/base/"
MARKER = "alice-web-v1.txt"
NOTE = b"""Alice web bundle, 2011 English edition
Drop the original ZIP or this folder onto the web player.
Keep this folder separate from desktop installations. Its textures and audio
use the browser player's codecs.
"""


def bundle(source: Path, output: Path, *, compact=False):
    manifest = json.loads((source / "manifest.json").read_bytes())
    expected = {name for name, _ in english()}
    expected.update(f"music/{i}.mp3" for i in range(1, 34))
    if manifest["version"] != 1 or set(manifest["files"]) != expected:
        raise ValueError("Expected the complete English 2011 stream")

    # Stored entries let the browser mount File slices without unpacking.
    # ZipInfo gives stable timestamps and plain headers without extra fields.
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        path = Path(tmp) / output.name
        prefix, marker = PREFIX, MARKER
        if compact:
            from compact import Compact, music

            encoder = Compact(ROOT / "build/compact-texture.so", Path(tmp))
            prefix, marker = "Alice-Web-Compact/base/", "alice-web-v2.txt"

        def chunks(name):
            ids = manifest["files"][name]
            if not ids:
                raise ValueError(f"Empty file: {name}")
            for index in ids:
                key, size = manifest["chunks"][index]
                if len(key) != 64 or any(c not in "0123456789abcdef" for c in key):
                    raise ValueError(f"Invalid object name for {name}")
                data = (source / key).read_bytes()
                if len(data) != size or hashlib.sha256(data).hexdigest() != key:
                    raise ValueError(f"Corrupt object for {name}")
                yield data

        with ZipFile(path, "w") as archive:
            archive.writestr(ZipInfo(prefix + marker), NOTE)
            for name in sorted(expected):
                if compact and name in {"pak1_large.pk3", "pak2.pk3", "pak3.pk3"}:
                    data = encoder.pack(b"".join(chunks(name)))
                    archive.writestr(ZipInfo(prefix + name), data)
                elif compact and name.endswith(".mp3"):
                    data = music(b"".join(chunks(name)), Path(tmp))
                    archive.writestr(ZipInfo(prefix + name[:-4] + ".opus"), data)
                else:
                    with archive.open(ZipInfo(prefix + name), "w") as dst:
                        for data in chunks(name):
                            dst.write(data)
        if compact:
            print(f"{encoder.changed} opaque scenery textures converted")
        path.replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compact", action="store_true")
    args = parser.parse_args()
    output = (
        ROOT / "build" / ("Alice-Web-Compact.zip" if args.compact else "Alice-Web.zip")
    )
    bundle(ROOT / "build/stream", output, compact=args.compact)
    print(f"{output} ({output.stat().st_size / 2**20:.2f} MiB)")
