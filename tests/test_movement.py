"""Boundary cases in the independent movement replay world."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from replay_movement import intersect

FLOOR = [(2, 1, 0)]
CURB = [(2, 1, 16), (0, -1, 9)]


class Sweeps(unittest.TestCase):
    def test_touching(self):
        self.assertIsNone(intersect((1, 0, 2), (1, 0, 0), FLOOR))
        self.assertIsNone(intersect((1, 0, 0), (1, 0, 2), FLOOR))
        self.assertIsNone(intersect((1, 0, 0), (2, 0, 0), FLOOR))
        self.assertEqual(
            intersect((1, 0, 0), (1, 0, -2), FLOOR),
            (0, False, False, 2, 1, [1, 0, 0]),
        )

    def test_start_and_all_solid_are_distinct(self):
        self.assertEqual(intersect((0, 0, -1), (0, 0, -2), FLOOR)[1:3], (True, True))
        self.assertEqual(intersect((0, 0, -1), (0, 0, 0), FLOOR)[1:3], (True, False))

    def test_curb(self):
        self.assertEqual(
            intersect((1, 2, 3), (17, 4, 5), CURB),
            (0.5, False, False, 0, -1, [9, 3, 4]),
        )
        self.assertEqual(
            intersect((10, 4, 32), (10, 4, 0), CURB),
            (0.5, False, False, 2, 1, [10, 4, 16]),
        )
        # Leaving the lower half-space before entering the side, or at the
        # same instant, only grazes the boundary.
        for height in (32, 33):
            self.assertIsNone(intersect((1, 2, 0), (17, 4, height), CURB))
