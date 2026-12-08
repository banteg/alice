"""Small synthetic PE export directories and i386 API table stores."""

import sys
import unittest
from pathlib import Path
from struct import pack, pack_into

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from dll_api import imported, stores
from link_audit import Contribution, Reference, Region, Symbol
from pe_symbols import Export, Image, Import
from probe_pmove import DIR32
from string_exports import declarations, exported_data

BASE, DATA = 0x401000, 0x430000


def reference(offset, name, kind=0):
    return Reference(offset, DIR32, Symbol(name, 0, 0, kind, 2))


def body(code, *refs):
    return Contribution("api.c", 1, Symbol("_GetAPI", 0, 1, 32, 2), code, refs)


class ExportTests(unittest.TestCase):
    def setUp(self):
        pe = 128
        self.data = data = bytearray(1024)
        pack_into("<I", data, 60, pe)
        pack_into("<4sHH12xH", data, pe, b"PE\0\0", 0x14C, 1, 224)
        pack_into("<H", data, pe + 24, 0x10B)
        pack_into("<I", data, pe + 52, 0x400000)
        pack_into("<II", data, pe + 120, 0x1000, 80)
        pack_into("<8sIIII", data, pe + 248, b".text", 1024, 0x1000, 512, 512)
        pack_into("<6I", data, 528, 5, 2, 2, 0x1028, 0x1030, 0x1038)
        pack_into("<4I2H", data, 552, 0x1210, 0x1100, 0x103C, 0x1047, 1, 0)
        data[572:587] = b"GetGameAPI\0var\0"

    def test_ordinal_indirection_and_named_uninitialized_data(self):
        self.assertEqual(
            Image(self.data).exports(),
            {
                "GetGameAPI": Export(6, 0x401100),
                "var": Export(5, 0x401210),
            },
        )

    def test_reject_forwarders_missing_names_and_invalid_indices(self):
        for offset, value in (
            (556, 0x1020),
            (556, 0),
            (556, 0x1400),
            (564, 0x103C),
            (564, 0x1210),
            (568, 2),
        ):
            with self.subTest(offset=offset, value=value):
                image = bytearray(self.data)
                pack_into("<I", image, offset, value)
                with self.assertRaises(ValueError):
                    Image(image).exports()

    def import_image(self):
        data = self.data
        pack_into("<II", data, 128 + 128, 0x1100, 40)
        pack_into("<5I", data, 768, 0x1140, 0, 0, 0x1130, 0x1150)
        data[816:824] = b"Pad.dll\0"
        for offset in (832, 848):
            pack_into("<3I", data, offset, 0x80000002, 0x1160, 0)
        data[864:871] = b"\x02\0Poll\0"
        return data

    def test_imports_keep_name_hints_and_ordinals_distinct(self):
        data = self.import_image()
        for table in (0x1140, 0):
            pack_into("<I", data, 768, table)
            self.assertEqual(
                list(Image(data).imports()),
                [Import("Pad.dll", 2, 0x401150), Import("Pad.dll", "Poll", 0x401154)],
            )

    def test_reject_bound_or_unterminated_imports(self):
        for offset, value in ((848, 0x501020), (788, 1), (784, 0), (260, 20)):
            with self.subTest(offset=offset):
                data = self.import_image()
                pack_into("<I", data, offset, value)
                with self.assertRaises(ValueError):
                    list(Image(data).imports())


class StringExportTests(unittest.TestCase):
    def test_exact_decorations_and_data(self):
        self.assertEqual(
            declarations(b"-defaultlib:LIBCMT -export:??1str@@QAE@XZ /EXPORT:?x,DATA"),
            {"??1str@@QAE@XZ": "method", "?x": "data"},
        )
        for invalid in (
            b"-export:?x -export:?x,data",
            b"-export:?x,noname",
            b"-export:other",
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                declarations(invalid)

    def test_read_complete_literal_or_one_zero_initialized_byte(self):
        name = "??_C@format"
        symbols = {1: Symbol(name, 0, 1, 0, 2)}

        def read(segment, raw, size, refs=0):
            obj = bytes(36) + pack("<I", size)
            return exported_data(obj, symbols, [(segment, 0, raw, 0, refs)], name)

        self.assertEqual(read(b".bss", b"", 1), b"\0")
        self.assertEqual(read(b".rdata", b"%d\0", 3), b"%d\0")
        for invalid in (
            (b".bss", b"", 4),
            (b".rdata", b"%d\0", 2),
            (b".rdata", b"%d\0", 3, 1),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                read(*invalid)


class InterfaceTests(unittest.TestCase):
    def setUp(self):
        self.data = Region(DATA, b"", 1024)
        self.code = body(
            b"\xc7\x05" + pack("<II", 4, 0) + b"\xb8" + bytes(4) + b"\xc3",
            reference(2, "table"),
            reference(6, "func", 32),
            reference(11, "table"),
        )

    def read(self, field=DATA + 4, callback=BASE + 16, table=DATA):
        raw = (
            b"\xc7\x05"
            + pack("<II", field, callback)
            + b"\xb8"
            + pack("<I", table)
            + b"\xc3\xc3"
        )
        return stores(self.code, BASE, Region(BASE, raw, len(raw)), self.data, "table")

    def test_normalize_field_displacement_and_compare_return(self):
        self.assertEqual(self.read(), (DATA, {4: ("func", BASE + 16)}))
        for change in ({"field": DATA + 8}, {"callback": DATA}, {"table": DATA + 4}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.read(**change)

    def test_reject_callback_addend(self):
        self.code.code = self.code.code[:6] + pack("<I", 1) + self.code.code[10:]
        with self.assertRaisesRegex(ValueError, "unadjusted"):
            self.read()

    def test_import_copy_checks_length_and_destination_range(self):
        code = b"\xb9" + pack("<I", 111) + b"\xbf" + bytes(4) + b"\xf3\xa5"
        source = body(code, reference(6, "gi"))

        def read(dest, count):
            raw = code[:6] + pack("<I", dest) + code[10:]
            return imported(
                source, BASE, Region(BASE, raw, len(raw)), self.data, "gi", count
            )

        self.assertEqual(read(DATA, 111), DATA)
        with self.assertRaises(ValueError):
            read(DATA, 112)
        with self.assertRaises(ValueError):
            read(DATA + 1024 - 440, 111)
