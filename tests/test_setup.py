"""Exercise the local import gates with tiny generated fixtures."""

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import references


class SetupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_disc_track_strips_only_framing(self):
        sectors = [bytes([x]) * 2048 for x in (12, 31)]
        archive = self.root / "disc.zip"
        with ZipFile(archive, "w") as z:
            z.writestr(
                "disc.bin",
                b"".join(
                    b"\0" + b"\xff" * 10 + b"\0" * 4 + b"\1" + s + bytes(288)
                    for s in sectors
                ),
            )
        iso = self.root / "disc.iso"
        references.disc2_iso(archive, iso)
        self.assertEqual(iso.read_bytes(), b"".join(sectors))

    def test_malformed_disc_rejected(self):
        archive = self.root / "disc.zip"
        with ZipFile(archive, "w") as z:
            z.writestr("disc.bin", bytes(2352))
        with self.assertRaisesRegex(ValueError, "Mode 1"):
            references.disc2_iso(archive, self.root / "bad.iso")

    def test_reject_wrong_cached_archive_without_overwriting_it(self):
        path = self.root / "disc.iso"
        path.write_bytes(b"wrong")
        with self.assertRaisesRegex(ValueError, "expected"):
            references.archive(self.root, (path.name, "unused", "0" * 64), False)
        self.assertEqual(path.read_bytes(), b"wrong")

    def test_failed_import_never_publishes_partial_tree(self):
        path = self.root / "media.7z"
        path.write_bytes(b"fixture")

        def unpack(_, out, member):
            base = out / member
            base.mkdir(parents=True)
            (base / "pak0.pk3").write_bytes(b"changed")

        spec = (path.name, "unused", hashlib.sha256(path.read_bytes()).hexdigest())
        with (
            patch.dict(references.ARCHIVES, {"win-2011": [spec]}),
            patch.object(references, "unpack", unpack),
            self.assertRaisesRegex(ValueError, "unexpected length"),
        ):
            references.prepare("win-2011", self.root / "refs", self.root, False)
        self.assertEqual(list((self.root / "refs").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
