"""The public ledger may exist without media or a build directory."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import dashboard
from session import archive_sample, input_route, same_player

HEADER = "edition\tmap\tslot\tsaved_ms\trestored_ms\thealth\torigin\tcinematic\n"
ROW = "win-2011\tgvillage\tquicksave\t4250\t10250\t80\t1,2,3\t1\n"


class ProgressTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for key, path in (
            ("ROOT", self.root),
            ("DATA", self.root / "progress"),
            ("CAPTURES", self.root / "build/evidence"),
        ):
            self.enterContext(patch.object(dashboard, key, path))
        self.data = {
            "loaded": {"win-2011": ["gvillage"], "disc-2000": []},
            "scope": {"maps": ["gvillage"]},
            "restore": {"run": "checkpoints", "live": True},
            "scenes": {"title": "New Game"},
        }
        self.live = self.root / "build/checkpoints/results.tsv"
        self.live.parent.mkdir(parents=True)

    def test_only_complete_live_rows_count(self):
        self.assertFalse(dashboard.restores(self.data)["win-2011"])
        self.live.write_text(HEADER + ROW + "disc-2000\tgvill")
        restored = dashboard.restores(self.data)
        self.assertEqual(restored["win-2011"]["gvillage"]["saved_ms"], "4250")
        self.assertFalse(restored["disc-2000"])

    def test_recorded_rows_do_not_depend_on_build(self):
        self.data["restore"]["live"] = False
        dashboard.DATA.mkdir()
        (dashboard.DATA / "checkpoints.tsv").write_text(HEADER + ROW)
        self.assertIn("gvillage", dashboard.restores(self.data)["win-2011"])

    def test_reject_invalid_or_duplicate_evidence(self):
        for bad in (
            ROW + ROW,
            ROW.replace("gvillage", "absent"),
            ROW.replace("10250", "4100"),
            ROW.replace("1,2,3", "nan,0,0"),
            ROW.replace("quicksave", "../quicksave"),
        ):
            self.live.write_text(HEADER + bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                dashboard.restores(self.data)

    def test_only_approved_local_capture_paths_are_visible(self):
        self.live.write_text(HEADER + ROW)
        self.data["restored"] = dashboard.restores(self.data)
        restore = self.live.parent / "win-2011/gvillage/restore.png"
        restore.parent.mkdir(parents=True)
        restore.touch()
        (restore.parent / "secret.png").touch()
        title = self.root / "build/sessions/win-2011/title.png"
        title.parent.mkdir(parents=True)
        title.symlink_to(restore)
        self.assertEqual(
            dict(dashboard.captures(self.data)),
            {"/restores/win-2011/gvillage.png": restore},
        )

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
