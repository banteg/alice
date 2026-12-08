"""Check the Mac coverage notes against the pinned VorpalFix reader and shipped INI."""

import argparse
import hashlib
import re
from configparser import ConfigParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "f222cd1b6b40aceb46e9d41bdd071d9b968d0c55"
SAMPLE = "b5bf1718f8d8dc5c2f1d5c891725560578c650c2"


def pinned(path, sha):
    data = path.read_bytes()
    if hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() != sha:
        raise SystemExit(f"Unexpected upstream file {path}, see VORPALFIX.md")
    return data.decode("utf-8-sig")


def options(source, sample):
    ini = ConfigParser(interpolation=None)
    ini.optionxform = str
    ini.read_string(sample)
    shown = {(group, key) for group in ini.sections() for key in ini[group]}
    keys = {}
    for line in source.splitlines():
        if "IniHelper::Read" not in line:
            continue
        match = re.search(
            r'IniHelper::Read(?:Integer|Float|String)\("([a-zA-Z]+)", "(\w+)", ([^)]+)\)',
            line,
        )
        if not match:
            raise ValueError(f"Unparsed reader call: {line}")
        group, key, default = match.groups()
        if (group, key) in keys:
            raise ValueError(f"Duplicate key {group}.{key}")
        keys[group, key] = (default.removesuffix("f"), (group, key) in shown)
    if shown - keys.keys():
        raise ValueError(f"Unrecognized INI entries: {shown - keys.keys()}")
    return keys


def read_rows(notes, recipes):
    rows = {}
    group = None
    for line in notes.splitlines():
        if line.startswith("## "):
            group = line.removeprefix("## ")
        if not line.startswith("| `"):
            continue
        key, value, shown, detail, test = [s.strip() for s in line[1:-1].split("|")]
        key = key.strip("`")
        if (group, key) in rows:
            raise ValueError(f"Duplicate entry {group}.{key}")
        if shown not in ("yes", "—") or not detail or test not in recipes:
            raise ValueError(f"Check {group}.{key} description, sample flag and test")
        rows[group, key] = (value.strip("`"), shown == "yes")
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dir", type=Path, default=ROOT / ".local/vorpalfix")
    args = p.parse_args()
    expected = options(
        pinned(args.dir / "dllmain.cpp", SOURCE),
        pinned(args.dir / "VorpalFix.ini", SAMPLE),
    )
    recipes = set(
        re.findall(
            r"^([a-z][a-z0-9-]*)(?: [^:\n]*)?:",
            (ROOT / "justfile").read_text(),
            re.MULTILINE,
        )
    )
    actual = read_rows((ROOT / "VORPALFIX.md").read_text(), recipes)
    if actual != expected:
        changed = sorted(
            k
            for k in expected.keys() | actual.keys()
            if expected.get(k) != actual.get(k)
        )
        raise SystemExit(f"Review VorpalFix entries: {changed}")
    print(
        f"{len(actual)} options in the configuration reader, {sum(row[1] for row in actual.values())} in the example INI. All have Mac notes and a check."
    )


if __name__ == "__main__":
    main()
