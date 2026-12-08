"""Cross-ABI method order and identity checks for the Mac registry."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from mac_virtual import Method, compare_class, darwin, relation, slot_order, windows

BASE = ("__ZN6Entity9classinfoEv", "__ZN6EntityD1Ev", "__ZN6EntityD0Ev")
ORIGIN = ("__ZN6Entity9setOriginE6Vector", "__ZN6Entity9setOriginEv")
PC = [
    (0x1000, ["?classinfo@Entity@@UAEPAVClassDef@@XZ"]),
    (0x1020, ["??_EEntity@@UAEPAXI@Z"]),
    (0x1030, ["?setOrigin@Entity@@UAEXXZ"]),
    (0x1040, ["?setOrigin@Entity@@UAEXVVector@@@Z"]),
]


class MacVirtual(unittest.TestCase):
    def test_overload_order(self):
        self.assertEqual([i for i, _, _ in slot_order(BASE + ORIGIN)], [0, 1, 3, 2])
        matches = list(compare_class("Entity", BASE + ORIGIN, PC, PC))
        self.assertEqual(matches[2][0], ORIGIN[1])
        self.assertEqual(matches[3][0], ORIGIN[0])
        with self.assertRaisesRegex(ValueError, "overload"):
            list(slot_order(BASE + ORIGIN[::-1]))
        with self.assertRaisesRegex(ValueError, "slot 2"):
            list(compare_class("Entity", BASE + ORIGIN, PC[:2] + PC[2:][::-1], PC))

    def test_ambiguous_and_wrong_targets(self):
        ambiguous = [*PC[:3], (0x1040, PC[3][1] * 2)]
        with self.assertRaisesRegex(ValueError, "slot 3"):
            list(compare_class("Entity", BASE + ORIGIN, ambiguous, PC))
        with self.assertRaisesRegex(ValueError, "2011 Entity slot 2"):
            list(compare_class("Entity", BASE + ORIGIN, PC, PC[:2] + PC[2:][::-1]))
        with self.assertRaisesRegex(ValueError, "missing 2011 slot"):
            list(compare_class("Entity", BASE + ORIGIN, PC, PC[:3]))

    def test_explicit_parameter_differences(self):
        code = "?KeyEvent@UIWidget@@UAEHHH@Z"
        self.assertEqual(
            relation(darwin("__ZN8UIWidget8KeyEventEij"), code),
            "unsigned-second-argument",
        )
        self.assertIsNone(relation(darwin("__ZN8UIWidget8KeyEventEji"), code))
        self.assertIsNone(relation(darwin("__ZN10UICheckBox8KeyEventEij"), code))
        self.assertEqual(
            relation(
                darwin("__ZN10DialogText14ParseEntryFileEPcS0_"),
                "?ParseEntryFile@DialogText@@UAEXPBDPAD@Z",
            ),
            "mutable-first-argument",
        )
        self.assertEqual(
            relation(
                darwin("__ZN6Entity4bindEPS_i"), "?bind@Entity@@UAEXPAV1@W4qboolean@@@Z"
            ),
            "qboolean-to-int",
        )

    def test_type_references(self):
        result = windows("?getActivator@Entity@@UAEPAVEntity@@PAV2@@Z")
        self.assertEqual(result, (Method("Entity", "getActivator", "P6Entity"), "same"))
        with self.assertRaisesRegex(ValueError, "abbreviation"):
            windows("?getActivator@Entity@@UAEPAVActor@@PAV2@@Z")
        with self.assertRaisesRegex(ValueError, "arguments"):
            windows("?Think@Entity@@UAEX?@Z")
        with self.assertRaisesRegex(ValueError, "Darwin"):
            darwin("__ZN6Entity8ThinkEv")
