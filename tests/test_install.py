"""Release audits should catch leaked project files and non-system dependencies."""

import plistlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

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

    @patch("verify_install.subprocess.run")
    @patch("verify_install.subprocess.check_output")
    def test_app_layout(self, output, run):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Alice.app"
            for name in install.APP_FILES:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            info = root / "Contents/Info.plist"
            metadata = {
                "CFBundleExecutable": "Alice",
                "CFBundleIconFile": "Alice.icns",
                "CFBundleIdentifier": "dev.banteg.alice",
                "CFBundlePackageType": "APPL",
            }
            info.write_bytes(plistlib.dumps(metadata))

            def listing(command, **kwargs):
                if command[0] == "otool":
                    return "file:\n\t/usr/lib/libSystem.B.dylib\n"
                return (
                    install.APP_MODULES[command[-1].relative_to(root).as_posix()] + "\n"
                )

            output.side_effect = listing
            self.assertEqual(install.audit_app(root), Path("Contents/MacOS/Alice"))
            run.assert_called_once_with(
                ["codesign", "--verify", "--deep", "--strict", root], check=True
            )
            info.write_bytes(plistlib.dumps(dict(metadata, CFBundleExecutable="other")))
            with self.assertRaisesRegex(ValueError, "metadata"):
                install.audit_app(root)
            info.write_bytes(plistlib.dumps(metadata))
            output.side_effect = lambda *a, **kw: "_Unrelated\n"
            with self.assertRaisesRegex(ValueError, "Missing _GetGameAPI"):
                install.audit_app(root)
            (root / "Contents/Resources/pak0.pk3").touch()
            with self.assertRaisesRegex(ValueError, "Unexpected install"):
                install.audit_app(root)

    @patch("verify_install.subprocess.run")
    def test_app_archive_rejects_extra_files_before_extracting(self, run):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "mac.zip"
            with ZipFile(archive, "w") as z:
                for name in install.APP_FILES:
                    z.writestr(f"Alice.app/{name}", "")
                z.writestr("Alice.app/Contents/Resources/pak0.pk3", "")
            with self.assertRaisesRegex(ValueError, "archive contents"):
                install.check_app_archive(archive, Path(tmp))
            run.assert_not_called()
