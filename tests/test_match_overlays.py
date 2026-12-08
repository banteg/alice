"""Reproducible inputs for the Win32 object comparison."""

import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from struct import pack_into
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from match_overlays import demo_interfaces, game_date

import overlays


class DemoTests(unittest.TestCase):
    def test_failed_demo_compile_restores_disc_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            (stage / "src").mkdir()
            (stage / "match").mkdir()
            header = stage / "src/api.h"
            header.write_bytes(b"disc\n")
            (stage / "match/demo-interfaces.patch").write_bytes(
                b"--- a/api.h\n+++ b/api.h\n@@ -1 +1 @@\n-disc\n+demo\n"
            )
            with (
                patch.object(overlays, "ROOT", stage),
                self.assertRaisesRegex(RuntimeError, "failed compile"),
                demo_interfaces(stage),
            ):
                self.assertEqual(header.read_bytes(), b"demo\n")
                raise RuntimeError("failed compile")
            self.assertEqual(header.read_bytes(), b"disc\n")


class DateTests(unittest.TestCase):
    def test_calendar_day_at_six_hours_west_of_utc(self):
        dll = bytearray(80)
        pack_into("<I", dll, 60, 64)
        for hour, expected in ((5, b'"Dec 31 2000"'), (6, b'"Jan  1 2001"')):
            stamp = int(datetime(2001, 1, 1, hour, tzinfo=UTC).timestamp())
            pack_into("<4s4xI", dll, 64, b"PE\0\0", stamp)
            self.assertEqual(game_date(dll), expected)
        dll[64] = 0
        with self.assertRaisesRegex(ValueError, "PE header"):
            game_date(dll)
