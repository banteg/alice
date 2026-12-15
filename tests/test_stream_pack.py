"""Verify layout and trace grouping with synthetic media and no codec dependencies."""

import hashlib
import io
import json
import random
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from campaign_route import route as campaign_route
from stream_pack import ALIASES, MIB, Release, dependencies, english
from web_bundle import MARKER, PREFIX, bundle


def opened(name, pack="pak0.pk3"):
    return f"FS_FOpenFileRead: {name} (found in '/game/base/{pack}')\n"


def trace():
    return (
        opened("default.cfg")
        + opened("menu.wav")
        + opened("video/opening.roq")
        + "Server: gvillage\n"
        + opened(next(iter(ALIASES)), "pak5_mod.pk3")
        + opened("map.WAV")
        + "Server: pandemonium$player_start\n"
        + opened("map.wav")
        + opened("track.mp3")
        + "".join(f"Server: {row['destination']}\n" for row in campaign_route()[2:])
        + "INPUT frame=999 sample main-menu\n----- CL_Shutdown -----\n"
    )


class PackTests(unittest.TestCase):
    def test_web_bundle(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        chunks = []
        for data in (b"last", b"first"):
            key = hashlib.sha256(data).hexdigest()
            (tmp / key).write_bytes(data)
            chunks.append([key, len(data)])
        names = set(dict(english())) | {f"music/{i}.mp3" for i in range(1, 34)}
        files = {name: [1, 0] for name in names}
        manifest = {"version": 1, "chunks": chunks, "files": files}
        index = tmp / "manifest.json"
        index.write_text(json.dumps(manifest))
        output = tmp / "Alice-Web-Compact.zip"
        encoder = self.enterContext(patch("web_bundle.Compact")).return_value
        encoder.pack.side_effect = lambda data: b"packed-" + data
        encoder.changed = 0
        self.enterContext(
            patch("web_bundle.music", side_effect=lambda data, _: b"opus-" + data)
        )
        names = {n.replace(".mp3", ".opus") for n in names}
        bundle(tmp, output)
        original = output.read_bytes()
        with ZipFile(output) as archive:
            self.assertEqual(
                set(archive.namelist()), {PREFIX + n for n in names | {MARKER}}
            )
            for entry in archive.infolist():
                self.assertEqual(entry.compress_type, 0)
                self.assertEqual(entry.extra, b"")
                start = entry.header_offset + 30 + len(entry.filename)
                self.assertEqual(
                    original[start : start + entry.file_size], archive.read(entry)
                )
            self.assertEqual(archive.read(PREFIX + "pak0.pk3"), b"firstlast")
            self.assertEqual(archive.read(PREFIX + "pak3.pk3"), b"packed-firstlast")
            self.assertEqual(archive.read(PREFIX + "music/33.opus"), b"opus-firstlast")
            self.assertEqual(encoder.pack.call_count, 3)

        mounted = output.stat().st_ino
        bundle(tmp, output)
        self.assertEqual(output.stat().st_ino, mounted)

        (tmp / chunks[0][0]).write_bytes(b"lost")
        with self.assertRaisesRegex(ValueError, "Corrupt object"):
            bundle(tmp, output)
        files["save/quicksave.sav"] = [0]
        index.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "complete English"):
            bundle(tmp, output)
        self.assertEqual(output.read_bytes(), original)

    def test_trace(self):
        owners, route = dependencies(trace())
        self.assertEqual(route[:2], ["gvillage", "pandemonium$player_start"])
        self.assertEqual(owners["pak0.pk3", "map.wav"], ["gvillage", "pandemonium"])
        self.assertEqual(
            owners["pak5_mod.pk3", next(iter(ALIASES.values()))], ["gvillage"]
        )
        self.assertNotIn(("pak0.pk3", "video/opening.roq"), owners)
        for bad in (
            "",
            trace().split("Server: qlair")[0],
            trace().replace("Server: keep", ""),
        ):
            with self.assertRaises(ValueError):
                dependencies(bad)

    def test_english_allowlist(self):
        names = dict(english())
        self.assertEqual(
            {name for name in names if name.endswith(".pk3")},
            {
                f"pak{part}.pk3"
                for part in ("0", "1_large", "2", "3", "4_english", "5_mod")
            },
        )
        self.assertIn("INT/main2.urc", names)
        for name in names:
            self.assertNotRegex(name.lower(), r"deu|fra|esn|loc/|save/|\.dll$")

    def test_layout(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        encoder = SimpleNamespace(
            encode=lambda name, data: b"AOP1" + data,
            lib=SimpleNamespace(music_frames=lambda data, size: 1234),
        )
        release = Release(tmp, encoder, trace())
        noise = random.Random(1).randbytes
        files = {
            "map.WAV": noise(MIB + 1234),
            "track.mp3": noise(MIB),
            "video/opening.roq": noise(MIB // 2),
            "menu.wav": b"click",
            "default.cfg": b"settings",
        }
        source = tmp / "pak0.pk3"
        with ZipFile(source, "w") as archive:
            for name, data in files.items():
                archive.writestr(name, data)
        release.archive(source)

        def join(name):
            result = bytearray()
            for index in release.files[name]:
                key, size = release.chunks[index]
                data = (tmp / key).read_bytes()
                self.assertEqual(key, hashlib.sha256(data).hexdigest())
                self.assertEqual(size, len(data))
                self.assertLessEqual(size, MIB)
                result.extend(data)
            return bytes(result)

        with ZipFile(io.BytesIO(join("pak0.pk3"))) as output:
            self.assertIsNone(output.testzip())
            self.assertEqual(output.namelist(), list(files))
            self.assertEqual(output.getinfo("menu.wav").header_offset, 0)
            self.assertEqual(output.read("default.cfg"), files["default.cfg"])
            self.assertEqual(output.read("map.WAV"), b"AOP1" + files["map.WAV"])
            self.assertEqual(
                output.read("video/opening.roq"), files["video/opening.roq"]
            )
            self.assertEqual(
                output.read("track.mp3"), struct.pack("<4sII", b"AMP1", 1, 1234)
            )
        self.assertEqual(join("music/1.mp3"), files["track.mp3"])
        music = release.files["music/1.mp3"]
        self.assertEqual(len(music), 4)
        self.assertEqual([release.ahead[i] for i in music[:-1]], music[1:])
        self.assertNotIn(music[-1], release.ahead)
        menu = release.groups["menu"]
        self.assertEqual(menu, {release.files["pak0.pk3"][i] for i in (0, -1)})
        self.assertEqual(len(release.groups["gvillage"]), 2)
        self.assertTrue(menu.isdisjoint(release.groups["gvillage"]))
        # This map adds a PK3 record pointing to the first MP3 chunk.
        extra = release.groups["pandemonium"] - release.groups["gvillage"]
        self.assertEqual(extra & set(music), {music[0]})
        self.assertEqual(len(extra & set(release.files["pak0.pk3"])), 1)
        self.assertTrue(release.groups["gvillage"] <= release.groups["pandemonium"])
