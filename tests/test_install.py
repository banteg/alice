"""Release audits should catch leaked project files and non-system dependencies."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import verify_install as install


class InstallTests(unittest.TestCase):
    def test_directory_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for relative in (
                "bin/alice",
                "bin/libgame.so",
                "bin/libclient.so",
                "share/alice/LICENSE-sdl3.txt",
                "share/alice/LICENSE-sdl3_mixer.txt",
            ):
                path = root / relative
                path.parent.mkdir(exist_ok=True, parents=True)
                path.touch()
            self.assertEqual(install.audit(root, "linux"), Path("bin/alice"))
            (root / "base").symlink_to(root / "bin", target_is_directory=True)
            with self.assertRaises(ValueError):
                install.audit(root, "linux")
            (root / "base").unlink()
            (root / "bin/pak0.pk3").touch()
            with self.assertRaises(ValueError):
                install.audit(root, "linux")

    @patch("verify_install.subprocess.check_output")
    def test_macos_libs(self, run):
        module = Path("libclient.dylib")
        listing = "libclient.dylib:\n\t@rpath/libclient.dylib (compatibility version 0)\n\t/usr/lib/libSystem.B.dylib\n"
        run.return_value = listing
        install.check_dependencies(module)
        for lib in ("/opt/homebrew/lib/libSDL3.dylib", "@rpath/other.dylib"):
            run.return_value = listing + "\t" + lib + "\n"
            with self.assertRaises(ValueError):
                install.check_dependencies(module)

    @patch("verify_install.subprocess.check_output")
    def test_windows_exports_and_imports(self, run):
        binary = Path("libgame.dll")
        listing = (
            "Format: COFF-x86-64\nImport {\n  Name: KERNEL32.dll\n}\n"
            "Export {\n  Ordinal: 1\n  Name: GetGameAPI\n}\n"
        )
        run.return_value = listing
        install.check_windows(binary, "GetGameAPI")
        for bad in (
            listing.replace("x86-64", "i386"),
            listing.replace("KERNEL32.dll", "libwinpthread-1.dll"),
            listing.replace("GetGameAPI", "GetGameAPIextra"),
            listing.partition("Import {")[0],
        ):
            run.return_value = bad
            with self.assertRaises(ValueError):
                install.check_windows(binary, "GetGameAPI")
