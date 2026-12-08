"""Compare fresh launches and save/restore evidence from two complete Mac sweeps."""

import argparse
import csv
from pathlib import Path

from checkpoints import FIELDS
from playtest import MAPS, MEDIA, ROOT, check, snapshots
from session import archive_sample, require

LAUNCH = (
    "build",
    "edition",
    "map",
    "frame",
    "entities",
    "time",
    "health",
    "origin",
    "angles",
)
FRAMES = {
    "launch": (1, 60, 120),
    "save": (1, 60, 79, 80, 82, 100, 120),
    "restore": (1, 60, 120),
}
PNG = b"\x89PNG\r\n\x1a\n"


def results(folder, expected):
    with (folder / "results.tsv").open() as f:
        reader = csv.DictReader(f, delimiter="\t")
        require(reader.fieldnames == FIELDS, f"Unexpected result columns in {folder}")
        rows = {}
        for row in reader:
            key = row["edition"], row["map"]
            require(key not in rows, f"Duplicate checkpoint {key}")
            require(row["slot"] == "quicksave", f"Unexpected slot for {key}")
            require(
                0 < int(row["saved_ms"]) < int(row["restored_ms"]),
                f"Stale server time for {key}",
            )
            rows[key] = row
    require(
        rows.keys() == expected,
        f"Checkpoint set differs in {folder}: {rows.keys() ^ expected}",
    )
    return rows


def compare_frames(reference, other, stage):
    """Debug logs may contain additional frames. Require every release sample."""
    expected = FRAMES[stage]
    require(
        tuple(int(r["frame"]) for r in reference) == expected,
        f"Unexpected {stage} frames",
    )
    by_frame = {int(r["frame"]): r for r in other}
    require(len(by_frame) == len(other), f"Duplicate {stage} frame")
    for frame, row in zip(expected, reference, strict=True):
        require(frame in by_frame, f"Missing {stage} frame {frame}")
        actual = by_frame[frame]
        changed = sorted(
            k for k in row.keys() | actual.keys() if row.get(k) != actual.get(k)
        )
        require(not changed, f"{stage} frame {frame} differs in {changed}")
    return len(expected)


def log_and_capture(prefix, edition, name):
    text = prefix.with_suffix(".log").read_text(errors="replace")
    require(text.startswith(f"Edition: {edition[-4:]}\n"), f"Wrong edition in {prefix}")
    final = check(text, name, 120)
    png = prefix.with_suffix(".png").read_bytes()
    require(
        png.startswith(PNG) and png.endswith(b"IEND\xaeB\x60\x82"),
        f"Incomplete PNG at {prefix}",
    )
    return text, final, png


def compare_pair(paths, edition, name, stage):
    a, b = (log_and_capture(path, edition, name) for path in paths)
    count = compare_frames(snapshots(a[0]), snapshots(b[0]), stage)
    require(a[2] == b[2], f"{stage} captures differ")
    if stage != "launch":
        reports = [
            [line for line in text.splitlines() if line.startswith("NATIVE audio ")]
            for text in (a[0], b[0])
        ]
        require(
            len(reports[0]) == 1 and reports[0] == reports[1],
            f"{stage} mixer totals differ",
        )
    return count, (a, b)


def compare_checkpoint(app, asan, row):
    edition, name, slot = (row[k] for k in ("edition", "map", "slot"))
    count = 0
    archives = []
    for stage in ("save", "restore"):
        paths = [root / edition / name / stage for root in (app, asan)]
        samples, runs = compare_pair(paths, edition, name, stage)
        count += samples
        action = "write" if stage == "save" else "read"
        for text, final, _ in runs:
            record = archive_sample(text, action, slot)
            require(record["time"] == row["saved_ms"], "Archive timestamp differs")
            archives.append(record)
            if stage == "restore":
                require(f"Loading game...{slot}" in text, "No load record")
                require(
                    final["time"] == row["restored_ms"], "Restore timestamp differs"
                )
                for field in ("origin", "health", "cinematic"):
                    require(final[field] == row[field], f"Restore {field} differs")
    require(
        all(sample == archives[0] for sample in archives),
        "Archived player state changed",
    )
    return count


def compare(evidence, instrumented, app, asan):
    require(not app.samefile(asan), "Use two different checkpoint folders")
    require(not evidence.samefile(instrumented), "Use two different launch folders")
    pairs = {(edition, name) for name in MAPS for edition in MEDIA}
    rows = results(app, pairs)
    reference = results(asan, pairs)
    frames = 0
    launches = []
    for name in MAPS:
        for edition in MEDIA:
            key = edition, name
            try:
                paths = [root / edition / name for root in (evidence, instrumented)]
                count, runs = compare_pair(paths, edition, name, "launch")
                frames += count
                last = runs[0][1]
                launches.append((edition, name, *(last[k] for k in LAUNCH[3:])))
                require(rows[key] == reference[key], "Checkpoint results differ")
                frames += compare_checkpoint(app, asan, rows[key])
            except ValueError as error:
                raise ValueError(f"{edition} {name}: {error}") from error
    print(
        f"{len(pairs)} launches and paired restores, {frames} equal snapshots, "
        f"{len(pairs) * 3} byte-identical PNG pairs and {len(pairs) * 2} equal audio reports"
    )
    return launches


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence", type=Path, default=ROOT / "build/evidence")
    p.add_argument("--instrumented", type=Path, default=ROOT / "build/evidence-asan")
    p.add_argument("--app", type=Path, default=ROOT / "build/checkpoints-app")
    p.add_argument("--asan", type=Path, default=ROOT / "build/checkpoints-asan")
    p.add_argument("--build", help="revision of the tested app, required for --out")
    p.add_argument(
        "--out", type=Path, help="write a fresh launch table once all checks pass"
    )
    args = p.parse_args()
    if bool(args.out) != bool(args.build):
        p.error("Use --out and --build together")
    launches = compare(args.evidence, args.instrumented, args.app, args.asan)
    if args.out:
        with args.out.open("x", newline="") as f:
            writer = csv.writer(f, delimiter="\t", lineterminator="\n")
            writer.writerow(LAUNCH)
            writer.writerows((args.build, *row) for row in launches)


if __name__ == "__main__":
    main()
