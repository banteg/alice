"""Exercise the side module reader without needing an Emscripten installation."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from wasm_images import image_size

HEADER = b"\0asm\1\0\0\0\0"
NAME = b"\x08dylink.0"


def module(fields):
    data = NAME + fields
    return HEADER + bytes([len(data)]) + data


class ImageTests(unittest.TestCase):
    def size(self, data):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "game.wasm"
            path.write_bytes(data)
            return image_size(path)

    def test_static_memory_and_unknown_subsections(self):
        section = b"\x07\x02ab" + b"\x01\x05\xac\x02\x04\x08\x00"
        self.assertEqual(self.size(module(section)), 300)

    def test_incomplete_or_unusable_image(self):
        for bad in (
            b"not a module",
            HEADER + b"\x04\x03abc",
            module(b""),
            module(b"\x01\x04\x00\x04\x08\x00"),
            module(b"\x01\x05\x01\x04\x08\x00"),
            module(b"\x01\x01\x80\x02\x00"),
            module(b"\x01\x05\xff\xff\xff\xff\x10"),
            module(b"\x01\x04\x01\x00\x00\x00")[:-1],
        ):
            with self.subTest(data=bad), self.assertRaises(ValueError):
                self.size(bad)
