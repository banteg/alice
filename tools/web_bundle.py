"""Reassemble the private English stream as a seekable, local web ZIP."""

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


def bundle(source: Path, output: Path):
    manifest = json.loads((source / "manifest.json").read_bytes())
    expected = {name for name, _ in english()}
    expected.update(f"music/{i}.mp3" for i in range(1, 34))
    if manifest["version"] != 1 or set(manifest["files"]) != expected:
        raise ValueError("Expected the complete English 2011 stream")

    # Stored entries let the browser mount File slices without unpacking.
    # ZipInfo gives stable timestamps and plain headers without extra fields.
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        path = Path(tmp) / output.name
        with ZipFile(path, "w") as archive:
            archive.writestr(ZipInfo(PREFIX + MARKER), NOTE)
            for name in sorted(expected):
                ids = manifest["files"][name]
                if not ids:
                    raise ValueError(f"Empty file: {name}")
                with archive.open(ZipInfo(PREFIX + name), "w") as dst:
                    for index in ids:
                        key, size = manifest["chunks"][index]
                        if len(key) != 64 or any(
                            c not in "0123456789abcdef" for c in key
                        ):
                            raise ValueError(f"Invalid object name for {name}")
                        data = (source / key).read_bytes()
                        if len(data) != size or hashlib.sha256(data).hexdigest() != key:
                            raise ValueError(f"Corrupt object for {name}")
                        dst.write(data)
        path.replace(output)


if __name__ == "__main__":
    output = ROOT / "build/Alice-Web.zip"
    bundle(ROOT / "build/stream", output)
    print(f"{output} ({output.stat().st_size / 2**20:.2f} MiB)")
