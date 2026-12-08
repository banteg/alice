"""Check the C replay corpus and verdicts without private game inputs or a JIT."""

import sys
import unittest
from pathlib import Path
from struct import unpack
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import replay_c


class CandidateTests(unittest.TestCase):
    def test_roots_span_all_finite_positive_exponents(self):
        bits = set(replay_c.roots())
        self.assertEqual({v >> 23 for v in bits}, set(range(255)))
        self.assertTrue({0, 1, 0x7FFFFF, 0x800000, 0x7F7FFFFF} <= bits)

    def test_plane_layout_and_signs(self):
        masks = set()
        for data in replay_c.planes():
            *_, x, y, z, _distance, _kind, signs = unpack("<10fBB2x", data)
            self.assertEqual(signs, (x < 0) | ((y < 0) << 1) | ((z < 0) << 2))
            masks.add(signs)
        self.assertEqual(masks, set(range(8)))

    def test_mixer_covers_every_level_and_both_clips(self):
        levels = set()
        for samples in replay_c.mixes():
            self.assertTrue(0 < len(samples) <= 2048 and len(samples) % 2 == 0)
            levels.update(i >> 8 for i in samples)
        self.assertTrue(set(range(-32769, 32769)) <= levels)

    def test_extra_precision_alone_fails_replay(self):
        body = SimpleNamespace(entry=SimpleNamespace(name="_Q_rsqrt"))
        with (
            patch.object(replay_c, "original") as ref,
            patch.object(replay_c, "candidate") as candidate,
        ):
            ref.return_value.rsqrt.return_value = (1 << 63, 16383)
            candidate.return_value.rsqrt.return_value = ((1 << 63) + 1, 16383)
            with self.assertRaisesRegex(ValueError, "_Q_rsqrt"):
                replay_c.replay({}, body, 0, body)
