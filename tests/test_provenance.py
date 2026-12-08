"""Small offline fixtures for the source inventory. No game or SDK required."""

import hashlib
import sys
import unittest
from pathlib import Path
from struct import pack

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from provenance import checksums, fingerprints, overlap


def c13(path, *, offset=1, algorithm=1):
    def section(kind, data):
        return pack("<II", kind, len(data)) + data + bytes(-len(data) % 4)

    files = pack("<IBB16sxx", offset, 16, algorithm, b"0123456789abcdef")
    return pack("<I", 4) + section(0xF4, files) + section(0xF3, b"\0" + path + b"\0")


class ProvenanceTests(unittest.TestCase):
    def test_renamed_and_overlapping_pairs_count_once(self):
        data = [f"int variable{i} = {i};\n".encode() for i in range(32)]
        reconstruction = {"a.cpp": b"".join(data)}
        sdk = {
            "b.c": b"expressly written permission by Ritual Entertainment, Inc.\n"
            + b"".join(data[:17]).replace(b"\n", b"\r\n"),
            "c.c": b"".join(data[12:28]),
        }
        header, one, two = overlap(reconstruction, sdk)
        self.assertEqual(len(header), len(one))
        self.assertEqual(
            one[:9], ("a.cpp", 32, 28, "b.c", "Ritual Entertainment", 17, 1, 2, 17)
        )
        self.assertEqual(one[-1], hashlib.sha256(b"".join(data[:17])).hexdigest())
        self.assertEqual(two[:9], ("a.cpp", 32, 28, "c.c", "-", 16, 13, 1, 16))

    def test_sparse_lines_extend_but_cannot_seed(self):
        prefix = b"\n" * 20
        code = b"print(something);\n" * 12
        files = {"a.c": prefix + code, "b.h": prefix, "c.cpp": b"x" + code[1:]}
        _, a, b, c = overlap(files, {"sdk.c": prefix + code})
        self.assertEqual([a[2], b[2], c[2]], [32, 0, 0])

    def test_c13_uses_table_offsets_and_project_paths(self):
        path = rb"C:\Alice1\src\renderer\X.c"
        self.assertEqual(
            list(checksums([c13(path)])), [("renderer/x.c", b"0123456789abcdef".hex())]
        )
        self.assertFalse(list(checksums([c13(rb"C:\program files\x.h")])))
        for invalid in (c13(path, offset=3), c13(path, algorithm=2), c13(path)[:-5]):
            with self.assertRaises(ValueError):
                list(checksums([invalid]))

    def test_checksum_preserves_raw_matches_and_separates_crlf(self):
        files = {"a.h": b"A\n", "b.h": b"A\r\n"}
        hits = fingerprints(files)
        self.assertEqual(
            hits[hashlib.md5(files["a.h"]).hexdigest()], ["a.h@git", "b.h@lf"]
        )
        self.assertEqual(
            hits[hashlib.md5(files["b.h"]).hexdigest()], ["a.h@crlf", "b.h@git"]
        )
