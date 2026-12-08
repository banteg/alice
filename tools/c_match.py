"""Compare C candidates for Alice's naked x86 routines with the two visible engines."""

import argparse
import csv
import os
import shutil
import tempfile
from pathlib import Path

from link_audit import contributions, image_parts
from match_overlays import vc6_compatibility
from probe_pmove import ROOT, coff
from references import LOCAL
from survey import compile_project, load, matcher, project, stage_sources

import overlays

UNITS = {
    "q_math": ("_Q_rsqrt", "_BoxOnPlaneSide"),
    "snd_mix": ("_S_WriteLinearBlastStereo16",),
}


def compile_unit(args, stage, vc9, unit, tag):
    [(name, obj)] = compile_project(args, stage, "alice", vc9, unit=unit)
    if obj is None:
        raise ValueError(f"Failed compiling {name}, see {args.out}")
    (args.out / f"{unit}-{tag}.obj").write_bytes(obj)
    # Check the same compiler IDs as the movement probe.
    coff(obj, 0x00837809 if vc9 else 0x000A20FF)
    return {body.entry.name: body for body in contributions(name, obj)}


def compare(args, stage, vc9):
    build, exe = ("win-2011", "bin/alice.exe") if vc9 else ("demo-2000", "alice.exe")
    data = load(args.refs / build, build, exe)
    sections = image_parts(data)
    _, find, _ = matcher(data, sections[b".text"])
    with (ROOT / "analysis/pairs.tsv").open() as table:
        expected = {
            row["representative_symbol"]: int(row["va_2011" if vc9 else "va_2000"], 16)
            for row in csv.DictReader(table, delimiter="\t")
            if row["module"] == "alice" and row["reference"] == "demo-2000"
        }
    stage_sources(args.source, stage)
    if vc9:
        overlays.apply_to(stage / "src", "match/renderer")
        overlays.apply_to(stage / "src", "match/vc9")
    else:
        vc6_compatibility(stage, args.vc9)
    for unit, names in UNITS.items():
        original = compile_unit(args, stage, vc9, unit, "reference")
        # Substitute complete C units only in this temporary experiment. Keep
        # the survey and native build independent of the candidate directory.
        (path,) = [
            stage / "vs2008" / rel
            for rel, _ in project(stage, "alice", vc9)
            if Path(rel).stem == unit
        ]
        shutil.copyfile(args.candidates / path.name, path)
        candidate = compile_unit(args, stage, vc9, unit, "c")
        for name in names:
            ref, body = original[name], candidate[name]
            address = find(*ref.signature())
            if address != expected[name]:
                raise RuntimeError(f"{name} reference in {build}: {address}")
            # The usual survey mask gives a location, never an exact link proof.
            hit = find(*body.signature())
            status = "same location" if hit == address else "different"
            print(
                f"{build} {name} at {address:#010x} · original {len(ref.code)} B · "
                f"C {len(body.code)} B · {status}"
            )
            if args.replay:
                from replay_c import replay

                replay(sections, ref, address, body)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--replay", action="store_true", help="compare results in the x86 emulator"
    )
    p.add_argument("--source", type=Path, default=LOCAL / "upstream")
    p.add_argument("--refs", type=Path, default=LOCAL / "refs")
    p.add_argument("--vc9", type=Path, default=LOCAL / "vc9")
    p.add_argument("--candidates", type=Path, default=ROOT / "decomp/c")
    p.add_argument(
        "--cl",
        type=Path,
        default=os.environ.get("ALICE_CL", ROOT.parent / "crimson/tools/match/cl.sh"),
    )
    args = p.parse_args()
    args.jobs = 1
    for vc9 in (False, True):
        args.out = ROOT / "build/c-match" / ("vc9" if vc9 else "vc6")
        args.out.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            compare(args, Path(tmp), vc9)


if __name__ == "__main__":
    main()
