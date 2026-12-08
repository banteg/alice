"""Check the distinction between the 2000 comparison families and their targets."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from replay_strings import ROOT, ranks, targets


class StringTests(unittest.TestCase):
    def test_byte_order(self):
        for symbol in ("_Q_stricmp", "_Q_stricmpn", "__stricmp", "__strnicmp"):
            order = ranks(symbol)
            self.assertEqual(len(order), 256)
            self.assertEqual(order[ord("A")], order[ord("a")])
            self.assertEqual(order[ord("_")] < order[ord("a")], symbol.startswith("__"))
            self.assertEqual(order[255] < order[0], symbol.startswith("_Q"))
            self.assertNotEqual(order[0xC4], order[0xE4])

    def test_evidence_must_be_unambiguous_and_complete(self):
        table = ROOT / "analysis/string-calls.tsv"
        self.assertEqual(sum(map(len, targets(table).values())), 18)
        header, first, second, *other = table.read_text().splitlines()
        alias = second.split("\t")
        alias[3] = first.split("\t")[3]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "calls.tsv"
            for change in (
                [first],
                [first, second, first],
                [first, "\t".join(alias)],
                [first, second.rsplit("\t", 1)[0] + "\t0"],
            ):
                with self.subTest(change=change):
                    path.write_text("\n".join([header, *change, *other]))
                    with self.assertRaises(ValueError):
                        targets(path)
