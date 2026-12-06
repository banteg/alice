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
from stage_native import stage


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
        path = self.root / "demo.zip"
        with ZipFile(path, "w") as z:
            z.writestr("alice.exe", b"changed")
        spec = (path.name, "unused", hashlib.sha256(path.read_bytes()).hexdigest())
        with (
            patch.dict(references.ARCHIVES, {"demo-2000": [spec]}),
            self.assertRaises(KeyError),
        ):
            references.prepare("demo-2000", self.root / "refs", self.root, False)
        self.assertEqual(list((self.root / "refs").iterdir()), [])

    def test_reject_changed_source_before_staging(self):
        unit = self.root / "src/fgame/bg_pmove.c"
        unit.parent.mkdir(parents=True)
        unit.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            stage(self.root, self.root / "output")
        self.assertFalse((self.root / "output").exists())


if __name__ == "__main__":
    unittest.main()
