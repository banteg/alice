"""Cross-reference GL and Miles call spellings with the demo engine's strings.

This is a source scan of a pinned Git tree, not a preprocessor or a runtime trace.
Print one TSV row per candidate, including Miles names found only in the demo.
"""

import argparse
import hashlib
import io
import json
import re
import subprocess
import tarfile
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

REV = "9266deaeffdd553f525b863ee0f1ca5936e5c6d0"
ROOT = Path(__file__).resolve().parents[1]
SKIP = re.compile(rb'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"', re.DOTALL)
CALL = re.compile(rb"\b(qgl[A-Z]\w+|AIL_\w+)\s*\(")


def scan_sources(repo):
    tar = subprocess.check_output(["git", "-C", repo, "archive", REV, "src"])
    sites = defaultdict(list)
    with tarfile.open(fileobj=io.BytesIO(tar)) as tree:
        for entry in tree:
            if not entry.isfile() or not entry.name.endswith((".c", ".cpp", ".h")):
                continue
            body = tree.extractfile(entry).read()
            body = SKIP.sub(lambda m: b" " + b"\n" * m[0].count(b"\n"), body)
            lines = body.split(b"\n")
            for line, text in enumerate(lines, 1):
                for m in CALL.finditer(text):
                    sites[m[1].decode()].append(f"{entry.name}:{line}")
    return sites


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", type=Path, required=True, help="Alice1-decomp Git repo"
    )
    parser.add_argument("--demo", type=Path, required=True)
    args = parser.parse_args()
    demo = json.loads((ROOT / "decomp/builds.json").read_text())["demo-2000"]
    with ZipFile(args.demo) as archive:
        engine = archive.read("alice.exe")
    if hashlib.sha256(engine).hexdigest() != demo["images"]["alice.exe"]["sha256"]:
        parser.error("unexpected demo engine")
    strings = {
        s.decode()
        for s in engine.split(b"\0")
        if re.fullmatch(rb"gl[A-Z]\w+|_AIL_\w+@\d+", s)
    }
    miles = {s[1:].split("@")[0]: s for s in strings if s.startswith("_AIL_")}
    sites = scan_sources(args.source)
    print("call", "demo_lookup_string", "source_sites", "first_site", sep="\t")
    for name in sorted(set(sites) | set(miles)):
        symbol = name[1:] if name.startswith("qgl") else miles.get(name)
        rows = sites.get(name, [])
        print(
            name,
            symbol if symbol in strings else "-",
            len(rows),
            rows[0] if rows else "-",
            sep="\t",
        )


if __name__ == "__main__":
    main()
