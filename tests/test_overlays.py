"""Properties of the source overlay format, independent of the private inputs."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import overlays

HEADER = b"--- a/test.c\n+++ b/test.c\n"
EDIT = HEADER + b"@@ -99 +80 @@ old line numbers\n-old\n+new\n"


class RepositoryTests(unittest.TestCase):
    def test_all_checked_in_patches_parse_without_private_inputs(self):
        patches = list(overlays.ROOT.rglob("*.patch"))
        self.assertTrue(patches)
        for path in patches:
            with self.subTest(patch=path):
                self.assertTrue(list(overlays.parse(path)))


class OverlayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(overlays, "ROOT", self.root))
        self.folder = self.root / "group"
        self.folder.mkdir()

    def test_files_and_hunks_apply_in_order_with_byte_context(self):
        (self.folder / "02.patch").write_bytes(
            HEADER
            + b"@@ -1,2 +1,2 @@\n \xff\t \n-next\n+last\n"
            + b"--- a/sub/other.h\n+++ b/sub/other.h\n@@ -2 +2,0 @@\n-remove\n"
        )
        (self.folder / "01.patch").write_bytes(
            b"A rationale.\n\n" + EDIT + b"@@ -1 +1,2 @@\n-new\n+\xff\t \n+next\n"
        )
        files = {"test.c": b"prefixold\nold\n", "sub/other.h": b"keep\nremove\n"}
        overlays.apply(files, "group")
        self.assertEqual(
            files, {"test.c": b"prefixold\n\xff\t \nlast\n", "sub/other.h": b"keep\n"}
        )

    def test_a_stale_group_never_publishes_partial_edits(self):
        (self.folder / "edits.patch").write_bytes(
            EDIT + EDIT.replace(b"test.c", b"extra.c")
        )
        for src, error in [
            (None, "missing source"),
            (b"old \n", "missing context"),
            (b"old\nold\n", "ambiguous"),
        ]:
            with self.subTest(error=error):
                files = {"test.c": b"old\n"}
                if src is not None:
                    files["extra.c"] = src
                before = files.copy()
                with self.assertRaisesRegex(
                    ValueError, rf"edits\.patch:8: {error}.*extra\.c"
                ):
                    overlays.apply(files, "group")
                self.assertEqual(files, before)

    def test_duplicate_overlapping_context(self):
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            overlays.Hunk("location", b"x\nx\n", b"z\n").apply("file", b"x\nx\nx\n")

    def test_directory_overlay_validates_all_targets_and_returns_originals(self):
        (self.folder / "edit.patch").write_bytes(
            EDIT + EDIT.replace(b"test.c", b"extra.c")
        )
        a, b = self.root / "test.c", self.root / "extra.c"
        a.write_bytes(b"old\n")
        with self.assertRaisesRegex(ValueError, "missing source extra.c"):
            overlays.apply_to(self.root, "group")
        self.assertEqual(a.read_bytes(), b"old\n")
        b.write_bytes(b"prefix\nold\n")
        before = overlays.apply_to(self.root, "group/edit.patch")
        self.assertEqual(before, {a: b"old\n", b: b"prefix\nold\n"})
        self.assertEqual(a.read_bytes(), b"new\n")
        self.assertEqual(b.read_bytes(), b"prefix\nnew\n")

    def test_reject_incomplete_or_unsupported_diffs(self):
        invalid = (
            b"",
            b"@@ -2 +2 @@\n",
            HEADER,
            EDIT.replace(b"test.c", b"../other"),
            EDIT.replace(b"b/test.c", b"b/new.c"),
            EDIT.replace(b"-99", b"-99,0"),
            EDIT.replace(b"+80", b"+80,2"),
            EDIT.replace(b"-old", b" old"),
            EDIT[:-1],
            EDIT + b"+extra\n",
            HEADER + b"@@ malformed\n",
        )
        for data in invalid:
            with self.subTest(data=data), self.assertRaises(ValueError):
                (self.folder / "bad.patch").write_bytes(data)
                overlays.load("group")

    def test_missing_group_fails(self):
        with self.assertRaisesRegex(ValueError, "No patches"):
            overlays.load("typo")
