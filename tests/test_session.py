import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from session import archive_sample, input_route, same_player


class SessionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_player_comparison_rejects_wrong_state(self):
        row = {
            "map": "gvillage",
            "health": "80",
            "skill": "1",
            "frame": "120",
            "origin": "1,2,3",
            "angles": "0,90,0",
        }
        same_player(row, dict(row, origin="1.001,2,3"))
        for field, value in (
            ("map", "keep"),
            ("health", "79"),
            ("skill", "0"),
            ("origin", "1,2,4"),
            ("angles", "0,nan,0"),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                same_player(row, dict(row, **{field: value}))

    def test_campaign_requires_controls_and_capture_markers(self):
        source, output = self.root / "input", self.root / "output"
        frames = {"exit": self.root / "at exit.png"}
        for invalid in ("1 cmd map keep\n2 sample exit", "1 down W", "1 capture foo"):
            source.write_text(invalid)
            with self.assertRaises(ValueError):
                input_route(source, output, frames)
        source.write_text("# play\n1 down W\n2 sample exit\n")
        input_route(source, output, frames)
        self.assertEqual(
            output.read_text(), f"1 down W\n2 sample exit\n2 capture {frames['exit']}\n"
        )

    def test_archive_observation_must_be_unique_and_finite(self):
        row = (
            "ARCHIVE read slot=test time=100 health=80 mana=100 "
            "origin=1,2,3 velocity=0,0,0 angles=0,90,0\n"
        )
        self.assertEqual(archive_sample(row, "read", "test")["time"], "100")
        for bad in (
            row + row,
            row.replace("1,2,3", "inf,0,0"),
            row.replace("test", "test2"),
        ):
            with self.assertRaises(ValueError):
                archive_sample(bad, "read", "test")


if __name__ == "__main__":
    unittest.main()
