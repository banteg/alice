"""Build the private English web media from verified retail files and a campaign trace."""

import argparse
import ctypes
import hashlib
import io
import json
import re
import struct
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from campaign_route import route as campaign_route
from references import PINS, ROOT, digest

MIB = 1024 * 1024
OPEN = re.compile(r"FS_FOpenFileRead: (.+) \(found in '/game/base(?:/([^']+))?'\)")
ALIASES = dict(
    re.findall(
        r'\{"([^"]+)",\s*"([^"]+)"\}', (ROOT / "native/port/remaster.inc").read_text()
    )
)


def english():
    # Never publish loose files discovered by walking a player's directory.
    for path, pin in PINS["win-2011"].items():
        if not path.startswith("bin/base/"):
            continue
        name = path.removeprefix("bin/base/")
        if name.startswith(("DEU/", "ESN/", "FRA/", "loc/")):
            continue
        if not re.search(r"_(fra|deu|esn)\.", name):
            yield name, pin


def dependencies(text):
    owners = defaultdict(list)
    route = []
    group = "menu"
    for line in text.splitlines():
        if line.startswith("Server: "):
            target = line.split()[1].lower()
            route.append(target)
            group = target.partition("$")[0]
        match = OPEN.fullmatch(line)
        if not match:
            continue
        name, archive = match.groups()
        name = name.replace("\\", "/").lower()
        if archive == "pak5_mod.pk3":
            name = ALIASES.get(name, name)
        if name.startswith("maps/") and name.endswith(".bsp"):
            group = Path(name).stem
        if name == "title_bg.tga" or name.startswith("video/"):
            continue  # Optional title and movies are demand-only.
        key = (archive, name)
        if group not in owners[key]:
            owners[key].append(group)
    if (
        route != [row["destination"] for row in campaign_route()]
        or ("pak0.pk3", "default.cfg") not in owners
        or " sample main-menu\n" not in text
        or "----- CL_Shutdown -----" not in text
    ):
        raise ValueError("Expected a complete 2011 web campaign log with --trace")
    return owners, route


class Encoder:
    def __init__(self, helper):
        self.lib = ctypes.CDLL(str(helper.resolve()))
        self.out = ctypes.create_string_buffer(16 * MIB)
        self.sizes = Counter()

    def encode(self, name, data):
        if name.endswith(".tga"):
            # Only replace bottom-up truecolour UI images. Other TGA readers
            # (light styles, saves) still expect the original byte layout.
            if data[2] not in (2, 10) or data[16] not in (24, 32) or data[17] & 0x30:
                return data
            from PIL import Image

            with Image.open(io.BytesIO(data)) as image:
                data = (
                    struct.pack("<III", *image.size, int(data[16] == 32))
                    + image.convert("RGBA").tobytes()
                )
        if name.endswith((".ftx", ".tga")):
            w, h, _ = struct.unpack_from("<III", data)
            if len(data) != 12 + 4 * w * h or not (0 < w <= 4096 and 0 < h <= 4096):
                raise ValueError(name)
            size = self.lib.texture(data[12:], w, h, self.out, len(self.out))
            if not size:
                raise ValueError(f"Lossless verification failed for {name}")
            result = b"AWP1" + data[:12] + self.out[:size]
            self.sizes["WebP"] += len(result)
            return result
        # Retain all RIFF metadata, including cue points, verbatim. Only
        # the data chunk is replaced. The decoder restores its exact length.
        fmt, channels, rate, _, _, bits = struct.unpack_from("<HHIIHH", data, 20)
        if (fmt, channels, bits) != (1, 1, 16) or rate not in (22050, 44100):
            raise ValueError(name)
        pos = 12
        while True:
            tag, n = struct.unpack_from("<4sI", data, pos)
            pos += 8
            if tag == b"data":
                break
            pos += n + n % 2
        if pos + n > len(data) or n % 2:
            raise ValueError(name)
        size = self.lib.sound(data[pos : pos + n], n, rate, self.out, len(self.out))
        if not size:
            raise ValueError(f"Opus encoding failed for {name}")
        header = struct.pack("<4sIII", b"AOP1", pos, n, len(data) - pos - n)
        result = header + data[:pos] + data[pos + n :] + self.out[:size]
        self.sizes["Opus"] += len(result)
        return result


class Release:
    def __init__(self, out, encoder, trace):
        self.out = out
        self.encoder = encoder
        self.owners, self.route = dependencies(trace)
        self.files = defaultdict(list)
        self.groups = defaultdict(set)
        self.ahead = {}
        self.chunks = []
        self.music = 0

    def add(self, name, data, groups, *, sequential=False):
        # Joining a file's parts in order reproduces its bytes. Two files
        # may share a hash even when their read-ahead targets differ.
        step = 256 * 1024 if sequential else MIB
        previous = None
        for pos in range(0, len(data), step):
            chunk = data[pos : pos + step]
            key = hashlib.sha256(chunk).hexdigest()
            temporary = self.out / (key + ".tmp")
            temporary.write_bytes(chunk)
            temporary.replace(self.out / key)
            index = len(self.chunks)
            self.chunks.append((key, len(chunk)))
            self.files[name].append(index)
            if previous is not None and sequential:
                self.ahead[previous] = index
            if not sequential or pos == 0:
                for group in groups:
                    self.groups[group].add(index)
            previous = index

    def archive(self, path):
        name = path.name
        # Cluster adjacent local headers by first use, retaining the
        # original central directory order for file enumeration and aliases.
        batches = defaultdict(list)
        with ZipFile(path) as src:
            for i, entry in enumerate(src.infolist()):
                key = entry.filename.lower()
                groups = self.owners[name, key]
                batch = groups[0] if groups else "other"
                if key.endswith(".roq"):
                    batch = key
                batches[batch].append((i, entry))
            output = io.BytesIO()
            order = {}
            spans = []
            with ZipFile(output, "w") as dst:
                for batch, entries in sorted(
                    batches.items(), key=lambda b: b[0] != "menu"
                ):
                    start = output.tell()
                    uses = []
                    for i, entry in entries:
                        key = entry.filename.lower()
                        groups = self.owners[name, key]
                        data = src.read(entry)
                        mode = ZIP_DEFLATED
                        if key.endswith((".ftx", ".wav")) or (
                            key.endswith(".tga")
                            and key.startswith(("ui/", "gfx/", "fonts/"))
                        ):
                            encoded = self.encoder.encode(key, data)
                            if encoded is not data:
                                data, mode = encoded, ZIP_STORED
                        elif key.endswith(".mp3"):
                            frames = self.encoder.lib.music_frames(data, len(data))
                            if not frames:
                                raise ValueError(key)
                            self.music += 1
                            self.add(
                                f"music/{self.music}.mp3", data, groups, sequential=True
                            )
                            data = struct.pack("<4sII", b"AMP1", self.music, frames)
                            mode = ZIP_STORED
                        item = ZipInfo(entry.filename)
                        order[item] = i
                        uses.append((output.tell(), groups))
                        dst.writestr(item, data, compress_type=mode)
                    # libc may read ahead into the next region. Never let
                    # parsing the last local header pull in an unrelated map.
                    output.write(bytes(2048))
                    dst.start_dir = output.tell()
                    spans.append((batch, start, dst.start_dir, uses))
                dst.filelist.sort(key=order.get)
            view = output.getbuffer()
            for batch, start, end, uses in spans:
                # Unzip searches backwards for EOCD in blocks of about 1 KiB.
                if end == dst.start_dir:
                    end -= 2048
                # Keep the PK signature resident even in packs with no menu assets.
                if start == 0 and batch != "menu":
                    cut = min(end, 2048)
                    self.add(name, view[:cut], ["menu"])
                    start = cut
                if batch.endswith(".roq"):
                    self.add(name, view[start:end], [], sequential=True)
                    continue
                if end <= start:
                    continue
                first = len(self.chunks)
                self.add(name, view[start:end], [])
                # Reused assets can belong to many maps. A direct save
                # restore should prefetch them even without earlier levels.
                for j, (offset, groups) in enumerate(uses):
                    stop = uses[j + 1][0] if j + 1 < len(uses) else end
                    if stop > start:
                        for group in groups:
                            self.groups[group].update(
                                range(
                                    first + (max(start, offset) - start) // MIB,
                                    first + (stop - 1 - start) // MIB + 1,
                                )
                            )
            self.add(name, view[dst.start_dir - 2048 :], ["menu"])

    def build(self, base):
        self.out.mkdir(parents=True, exist_ok=True)
        for name, pin in english():
            path = base / name
            digest(path, pin["sha256"])
            if name.endswith(".pk3"):
                print(f"Processing {name}", flush=True)
                self.archive(path)
            else:
                data = path.read_bytes()
                if name.endswith(".tga"):
                    data = self.encoder.encode(name, data)
                self.add(name, data, self.owners[None, name.lower()])
        groups = {name: sorted(ids) for name, ids in self.groups.items()}
        if any(target.partition("$")[0] not in groups for target in self.route):
            raise ValueError("The trace must record file opens on every map")
        manifest = {
            "version": 1,
            "files": self.files,
            "chunks": self.chunks,
            "groups": groups,
            "route": self.route,
            "ahead": self.ahead,
        }
        temp = self.out / "manifest.tmp"
        temp.write_text(json.dumps(manifest, separators=(",", ":")))
        temp.replace(self.out / "manifest.json")
        for name, size in self.encoder.sizes.items():
            print(f"{name}: {size / MIB:.2f} MiB")
        for group in ("menu", "gvillage", "pandemonium"):
            size = sum(self.chunks[i][1] for i in groups[group])
            print(f"{group}: {len(groups[group])} objects, {size / MIB:.2f} MiB")
        unique = dict(self.chunks)
        print(
            f"Full release: {len(unique)} objects, {sum(unique.values()) / MIB:.2f} MiB plus the manifest"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base", type=Path, default=ROOT / ".local/refs/win-2011/bin/base"
    )
    parser.add_argument(
        "--trace", type=Path, default=ROOT / "build/trace/win-2011/campaign.log"
    )
    parser.add_argument("--out", type=Path, default=ROOT / "build/stream")
    args = parser.parse_args()
    Release(
        args.out, Encoder(ROOT / "build/stream-encode.so"), args.trace.read_text()
    ).build(args.base)
