"""Inventory exact shared source runs and original VC9 source checksums offline."""

import argparse
import csv
import hashlib
import io
import subprocess
import tarfile
from collections import defaultdict
from pathlib import Path
from struct import unpack_from

from probe_pmove import ROOT, sections
from references import LOCAL
from survey import REV, archive_members, load, union

SDK = "445026040df3131e5ee696b1675370269b363818"
WINDOW = 12
MIN_CHARS = 128


def sources(repo, revision, prefix):
    """Read only the named Git tree. Local edits and line-ending settings cannot leak in."""
    data = subprocess.check_output(["git", "-C", repo, "archive", revision, prefix])
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        return {
            entry.name.removeprefix(prefix + "/"): archive.extractfile(entry).read()
            for entry in archive
            if entry.isfile() and entry.name.lower().endswith((".c", ".cpp", ".h"))
        }


def lines(raw):
    return raw.replace(b"\r\n", b"\n").splitlines(keepends=True)


def seeds(seq):
    """Keep exact line boundaries, tabs, comments and the final newline."""
    sizes = [len(b"".join(line.split())) for line in seq]
    weight = sum(sizes[:WINDOW])
    for i in range(len(seq) - WINDOW + 1):
        if weight >= MIN_CHARS:
            yield i, tuple(seq[i : i + WINDOW])
        if i + WINDOW < len(seq):
            weight += sizes[i + WINDOW] - sizes[i]


def index(files):
    table = defaultdict(list)
    for name, seq in files.items():
        for i, seed in seeds(seq):
            table[seed].append((name, i))
    return table


def spans(seq, library, table):
    """Extend each qualifying seed to the maximal equal run on its diagonal."""
    through = {}
    for i, seed in seeds(seq):
        for name, j in table.get(seed, ()):
            diagonal = name, i - j
            if i < through.get(diagonal, 0):
                continue
            other = library[name]
            lo, hi = 0, WINDOW
            while i + lo and j + lo and seq[i + lo - 1] == other[j + lo - 1]:
                lo -= 1
            while (
                i + hi < len(seq)
                and j + hi < len(other)
                and seq[i + hi] == other[j + hi]
            ):
                hi += 1
            through[diagonal] = i + hi
            yield name, i + lo, j + lo, hi - lo


def notice(raw):
    for holder in (b"Ritual Entertainment", b"2015"):
        if b"expressly written permission by " + holder + b", Inc." in raw:
            return holder.decode()
    return "-"


def overlap(files, sdk):
    library = {name: lines(raw) for name, raw in sdk.items()}
    table = index(library)
    yield (
        "reconstruction",
        "lines",
        "shared_lines",
        "sdk",
        "sdk_notice",
        "pair_lines",
        "alice_start",
        "sdk_start",
        "longest",
        "run_sha256",
    )
    for name, data in sorted(files.items()):
        seq = lines(data)
        matches = defaultdict(list)
        for path, i, j, count in spans(seq, library, table):
            matches[path].append((i, j, count))
        total = union((i, n) for runs in matches.values() for i, _, n in runs)
        if not matches:
            yield (name, len(seq), 0, "-", "-", 0, "-", "-", 0, "-")
        for path, runs in sorted(matches.items()):
            i, j, n = min(runs, key=lambda run: (-run[2], run[0], run[1]))
            digest = hashlib.sha256(b"".join(seq[i : i + n])).hexdigest()
            yield (
                name,
                len(seq),
                total,
                path,
                notice(sdk[path]),
                union((p, k) for p, _, k in runs),
                i + 1,
                j + 1,
                n,
                digest,
            )


def checksums(blocks):
    """Read C13 file checksums via byte offsets into the object's string table."""
    tables = {}
    for block in blocks:
        if block[:4] != b"\x04\0\0\0":
            raise ValueError("expected CodeView C13")
        p = 4
        while p < len(block):
            kind, length = unpack_from("<II", block, p)
            p += 8
            if p + length > len(block):
                raise ValueError("truncated CodeView subsection")
            if kind in (0xF3, 0xF4):
                if kind in tables:
                    raise ValueError("duplicate CodeView table")
                tables[kind] = block[p : p + length]
            p += (length + 3) & ~3
    if tables.keys() != {0xF3, 0xF4}:
        raise ValueError("missing CodeView file tables")
    names, records = tables[0xF3], tables[0xF4]
    # Each pinned record is a 6-byte header plus MD5 and 2 bytes of padding.
    if len(records) % 24:
        raise ValueError("truncated checksum table")
    for p in range(0, len(records), 24):
        i, length, kind = unpack_from("<IBB", records, p)
        if (length, kind) != (16, 1):
            raise ValueError("expected a VC9 MD5 checksum")
        if not 0 < i < len(names) or names[i - 1]:
            raise ValueError("invalid filename offset")
        path = names[i : names.index(b"\0", i)].decode().replace("\\", "/").lower()
        if path.startswith("c:/alice1/src/"):
            yield path.removeprefix("c:/alice1/src/"), records[p + 6 : p + 22].hex()


def fingerprints(files):
    found = defaultdict(list)
    for name, raw in sorted(files.items()):
        lf = raw.replace(b"\r\n", b"\n")
        variants = {lf.replace(b"\n", b"\r\n"): "crlf", lf: "lf", raw: "git"}
        for data, form in variants.items():
            found[hashlib.md5(data).hexdigest()].append(f"{name}@{form}")
    return found


def renderer(library, files, sdk):
    original = defaultdict(set)
    for unit, obj in archive_members(library):
        count = unpack_from("<H", obj, 2)[0]
        blocks = (
            b for key, _, b, _, _ in sections(obj, 20, count) if key == b".debug$S"
        )
        for path, md5 in checksums(blocks):
            original[path, md5].add(unit)
    candidates, older = fingerprints(files), fingerprints(sdk)
    yield ("alice1_src", "vc9_md5", "objects", "reconstruction_match", "sdk_match")
    for (path, md5), objects in sorted(original.items()):
        yield (
            path,
            md5,
            len(objects),
            ",".join(candidates[md5]) or "-",
            ",".join(older[md5]) or "-",
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, default=LOCAL / "upstream")
    p.add_argument("--sdk", type=Path, default=LOCAL / "fakk2-sdk")
    p.add_argument("--remaster", type=Path, default=LOCAL / "refs/win-2011")
    p.add_argument(
        "--write", action="store_true", help="update the two analysis tables"
    )
    args = p.parse_args()
    files = sources(args.source, REV, "src")
    sdk = sources(args.sdk, SDK, "source/source")
    lib = load(args.remaster, "win-2011", "lib/renderer.lib")
    shared = list(overlap(files, sdk))
    inputs = list(renderer(lib, files, sdk))
    for name, rows in [("source-overlap", shared), ("renderer-inputs", inputs)]:
        out = io.StringIO()
        csv.writer(out, delimiter="\t", lineterminator="\n").writerows(rows)
        path = ROOT / "analysis" / (name + ".tsv")
        if args.write:
            path.write_bytes(out.getvalue().encode())
        elif path.read_bytes() != out.getvalue().encode():
            raise SystemExit(f"comparison changed: {path}")
    hits = {r[0]: r[2] for r in shared[1:] if r[2]}
    flagged = {r[0] for r in shared[1:] if r[4] != "-"}
    print(
        f"{len(hits)}/{len(files)} files share {sum(hits.values())} lines with the {len(sdk)} SDK files, {len(flagged)} overlap files with permission notices"
    )
    print(
        f"{len(inputs) - 1} original renderer inputs, {sum(r[3] != '-' for r in inputs[1:])} reconstruction and {sum(r[4] != '-' for r in inputs[1:])} SDK checksum matches"
    )


if __name__ == "__main__":
    main()
