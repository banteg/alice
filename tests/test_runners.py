"""Keep check selection, profiles and campaign defaults independent of game data."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import campaign
from playtest import (
    MEDIA,
    ROOT,
    check_errors,
    check_parser,
    editions,
    temporary_profile,
)


class RunnerTests(unittest.TestCase):
    def test_edition_paths_and_disposable_profiles(self):
        parser = check_parser("check", "console", ROOT / "build/automation/alice")
        with tempfile.TemporaryDirectory() as tmp:
            args = parser.parse_args(["--out", tmp, "--binary", "custom"])
            self.assertEqual(args.binary, Path("custom"))
            runs = list(editions(args))
            self.assertEqual([edition for edition, _, _ in runs], list(MEDIA))
            for edition, media, out in runs:
                self.assertEqual(media, ROOT / ".local/refs" / MEDIA[edition])
                self.assertEqual(out, Path(tmp).resolve() / edition)
                with temporary_profile(out) as profile:
                    self.assertEqual(profile.parent, out)
                    self.assertTrue(profile.is_dir())
                self.assertFalse(profile.exists())
                self.assertTrue(out.exists())
            args.edition = "disc-2000"
            self.assertEqual(
                list(editions(args)), [run for run in runs if run[0] == args.edition]
            )

    def test_detect_errors_inside_prefixed_lines(self):
        for marker in ("Audio decode failed", "runtime error:", "AddressSanitizer:"):
            with (
                self.subTest(marker=marker),
                self.assertRaisesRegex(ValueError, "game.log"),
            ):
                check_errors(f"driver: {marker} details", "game.log")

    def routes(self, *args):
        with (
            patch.object(sys, "argv", ["campaign", *args]),
            patch.object(campaign, "run") as run,
        ):
            campaign.main()
        return [call.args[1:] for call in run.call_args_list]

    def test_campaign_default_only_plays_inputs(self):
        self.assertEqual(
            self.routes(),
            [
                (edition, "input", difficulty)
                for edition in MEDIA
                for difficulty in ("medium", "easy")
            ],
        )
        self.assertEqual(
            self.routes("--mode", "probe", "--edition", "disc-2000"),
            [("disc-2000", "probe")],
        )
        self.assertEqual(
            self.routes("--controller"),
            [(edition, "input", "medium") for edition in MEDIA],
        )
