"""Drive the launcher's layout checks with disposable, media-free fixtures."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

BINARY = Path(sys.argv.pop(1)).resolve()


class MediaTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name).resolve()
        self.install = self.cwd / "Alice's game – 英語"
        self.data = self.install / "bin"
        self.base = self.data / "base"
        self.prefs = self.cwd / "User Data"
        self.base.mkdir(parents=True)
        for name in ("pak0", "pak1_small", "pak2", "pak3", "pak4_english"):
            self.pack(name)

    def pack(self, name):
        with ZipFile(self.base / f"{name}.pk3", "w") as pak:
            pak.writestr("dummy.txt", b"fixture")

    def launch(self, *args, error=None):
        run = subprocess.run(
            [BINARY, "--check-data", *args],
            cwd=self.cwd,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if error is None:
            self.assertEqual(run.returncode, 0, run.stderr)
        else:
            self.assertNotEqual(run.returncode, 0)
            self.assertIn(error, run.stderr)
        return run.stdout.splitlines()

    def test_layouts_and_overrides(self):
        for choice in (self.base, self.data, self.install, self.install.name):
            with self.subTest(choice=choice):
                lines = self.launch("--data", choice, "--user-dir", self.prefs)
                self.assertIn("Edition: 2000", lines)
                self.assertIn(f"Media: {self.data}", lines)
                self.assertIn(f"Profile: {self.prefs}/2000", lines)
        self.assertFalse(self.prefs.exists())
        self.pack("pak1_large")
        self.pack("pak5_mod")
        self.launch("--data", self.data, error="default_pc.cfg")
        (self.base / "default_pc.cfg").write_text("test\n")
        self.launch("--data", self.install, error="INT/main2.urc")
        intl = self.base / "INT"
        intl.mkdir()
        for name in ("main2", "title", "newgame2", "loadsave2", "controls2", "quit2"):
            (intl / f"{name}.urc").write_text("test\n")
        (intl / "legalplate.tga").write_bytes(b"TGA")
        lines = self.launch("--data", self.base, "--user-dir", self.prefs)
        self.assertIn("Edition: 2011", lines)
        self.assertIn(f"Profile: {self.prefs}/2011", lines)
        lines = self.launch("--data", self.data, "--profile", "override")
        self.assertIn("Profile: override", lines)
        self.assertFalse((self.cwd / "override").exists())

    def test_missing_or_unusable_files(self):
        self.launch("--data", self.cwd, error="pak0.pk3")
        self.launch("--data", "", error="folder")
        textures = self.base / "pak1_small.pk3"
        textures.unlink()
        self.launch("--data", self.data, error="pak1_large.pk3")
        self.pack("pak1_large")
        for name in ("pak2", "pak3", "pak4_english"):
            path = self.base / f"{name}.pk3"
            path.write_bytes(b"bad ZIP")
            self.launch("--data", self.data, error=path.name)
            path.unlink()
            path.mkdir()
            self.launch("--data", self.data, error=path.name)
            path.rmdir()
            self.pack(name)

    def test_malformed_selection_and_relocation(self):
        self.prefs.mkdir()
        choice = self.prefs / "media.txt"
        for bad in (b"", b"/missing", b"." * 2048, bytes(self.data) + b"\0elsewhere"):
            choice.write_bytes(bad)
            self.launch("--user-dir", self.prefs, error="--data")
            self.assertEqual(choice.read_bytes(), bad)
        choice.write_text(str(self.data))
        self.assertIn("Edition: 2000", self.launch("--user-dir", self.prefs))
        self.data.rename(self.install / "moved")
        self.launch("--user-dir", self.prefs, error="--data")
        self.assertEqual(choice.read_text(), str(self.data))

    def test_separate_profile_and_options(self):
        for root in (self.install, self.data, self.base):
            self.launch("--data", self.data, "--profile", root, error="separate")
            self.launch("--data", self.data, "--user-dir", root, error="separate")
        self.launch("--choose-data", error="interactive")
        self.launch(
            "--data", self.data, "--profile", ".", "--user-dir", ".", error="--profile"
        )
        self.launch("--data", self.data, "--profile", "x" * 1100, error="--profile")


if __name__ == "__main__":
    unittest.main()
