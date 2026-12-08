"""Apply ordered unified diffs to copies of the pinned source, without offsets or fuzz."""

import re
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1] / "overlays"
HEADER = re.compile(rb"@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@(?: .*)?\n")
PATH = re.compile(rb"--- a/([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*)\n")


class Hunk(NamedTuple):
    label: str
    old: bytes
    new: bytes

    def apply(self, name, source):
        # Match whole lines, including at byte zero. rfind catches overlapping
        # matches too. Never use a line number to disambiguate repeated code.
        data, needle = b"\n" + source, b"\n" + self.old
        pos = data.find(needle)
        if pos < 0 or pos != data.rfind(needle):
            why = "missing" if pos < 0 else "ambiguous"
            raise ValueError(f"{self.label}: {why} context in {name}")
        return source[:pos] + self.new + source[pos + len(self.old) :]


def parse(path):
    """Read the text-only, same-path subset of unified diff used by our overlays."""
    lines = path.read_bytes().splitlines(keepends=True)
    i = 0

    def fail(reason):
        raise ValueError(f"{path}:{i + 1}: {reason}")

    # A short rationale can precede the first file.
    while i < len(lines) and not lines[i].startswith((b"---", b"+++", b"@@", b"diff ")):
        i += 1
    if i == len(lines):
        fail("no file headers")
    while i < len(lines):
        match = PATH.fullmatch(lines[i])
        if not match or {b".", b".."} & set(match[1].split(b"/")):
            fail("expected --- a/path relative to the source root")
        name = match[1].decode("ascii")
        i += 1
        if i == len(lines) or lines[i] != b"+++ b/" + match[1] + b"\n":
            fail("expected matching +++ b/path")
        i += 1
        if i == len(lines) or not lines[i].startswith(b"@@"):
            fail("missing hunk")
        while i < len(lines) and lines[i].startswith(b"@@"):
            header = HEADER.fullmatch(lines[i])
            if not header:
                fail("invalid hunk header")
            label = f"{path}:{i + 1}"
            before, after = (int(n or 1) for n in header.groups())
            if not before:
                fail("insertion requires context")
            i += 1
            old, new = [], []
            while len(old) < before or len(new) < after:
                if i == len(lines):
                    fail("truncated hunk")
                line = lines[i]
                if line[:1] not in b" +-" or not line.endswith(b"\n"):
                    fail("expected context, removal or addition with a final newline")
                if line[:1] != b"+":
                    old.append(line[1:])
                if line[:1] != b"-":
                    new.append(line[1:])
                if len(old) > before or len(new) > after:
                    fail("hunk length mismatch")
                i += 1
            yield name, Hunk(label, b"".join(old), b"".join(new))


def load(group):
    hunks = defaultdict(list)
    path = ROOT / group
    for patch in [path] if path.is_file() else sorted(path.glob("*.patch")):
        for name, hunk in parse(patch):
            hunks[name].append(hunk)
    if not hunks:
        raise ValueError(f"No patches in {group}")
    return hunks


def _changes(group, read):
    changed = {}
    for name, hunks in load(group).items():
        try:
            data = read(name)
        except (KeyError, FileNotFoundError) as exc:
            raise ValueError(f"{hunks[0].label}: missing source {name}") from exc
        for hunk in hunks:
            data = hunk.apply(name, data)
        changed[name] = data
    return changed


def apply(files, group):
    """Validate a whole group before publishing any change to the staged tree."""
    files.update(_changes(group, files.__getitem__))


def apply_to(root, group):
    """Patch a staged directory. Return the originals for temporary overlays."""
    originals = {}

    def read(name):
        path = root / name
        originals[path] = path.read_bytes()
        return originals[path]

    for name, data in _changes(group, read).items():
        (root / name).write_bytes(data)
    return originals
