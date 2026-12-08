"""Catch incomplete or drifted campaign evidence even when the final position matches."""

import csv
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from map_grid import FIELDS, compare, compare_frames, results


class MapGrid(unittest.TestCase):
    def test_all_release_frames(self):
        frames = [{"frame": str(f), "health": "100"} for f in (1, 60, 120)]
        extra = [frames[0], {"frame": "30"}, *frames[1:]]
        self.assertEqual(compare_frames(frames, extra, "restore"), 3)
        for missing in (frames[:1] + frames[-1:], frames + frames[:1]):
            with self.assertRaises(ValueError):
                compare_frames(frames, missing, "restore")
            with self.assertRaises(ValueError):
                compare_frames(missing, frames, "restore")
        for state in ({"health": "99"}, {"held": "1"}):
            with self.assertRaisesRegex(ValueError, "restore frame 60 differs"):
                compare_frames(
                    frames, [frames[0], frames[1] | state, frames[2]], "restore"
                )

    def test_no_reused_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with self.assertRaisesRegex(ValueError, "different checkpoint"):
                compare(folder, folder, folder, folder)

    def test_map_set(self):
        row = ("disc-2000", "tower1", "quicksave", "4250", "10250", "100", "1,2,3", "0")
        key = row[:2]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for data in ((row, row), (), (row[:4] + ("4250",) + row[5:],)):
                with (folder / "results.tsv").open("w", newline="") as f:
                    csv.writer(f, delimiter="\t").writerows((FIELDS, *data))
                with self.assertRaises(ValueError):
                    results(folder, {key})
