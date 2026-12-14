"""Compare C candidates for Alice's naked x86 routines with the original images."""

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
from survey import compile_project, load, matcher, project
from workspace import stage_sources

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


def compare_image(args, build, path, functions):
    data = load(args.refs / build, build, path)
    sections = image_parts(data)
    _, find, _ = matcher(data, sections[b".text"])
    module = Path(path).stem
    with (ROOT / "analysis/pairs.tsv").open() as table:
        column = "va_2011" if build == "win-2011" else "va_2000"
        expected = {
            row["representative_symbol"]: int(row[column], 16)
            for row in csv.DictReader(table, delimiter="\t")
            if row["module"] == module
        }
    for name, (ref, body) in functions.items():
        if module != "alice" and name not in UNITS["q_math"]:
            continue
        address = find(*ref.signature())
        # pairs.tsv uses retail DLLs for 2000. The demo DLLs have their
        # own layout, so locate their full sections independently.
        paired = module == "alice" or build != "demo-2000"
        if not isinstance(address, int) or (paired and address != expected[name]):
            raise ValueError(f"{name} reference in {build}/{module}: {address}")
        status = "different"
        if body.signature() == ref.signature():
            status = "equal with relocations masked"
        print(
            f"{build}/{module} {name} at {address:#010x} · original {len(ref.code)} B · "
            f"C {len(body.code)} B · {status}"
        )
        if args.replay:
            from replay_c import replay

            replay(sections, ref, address, body)


def compare(args, stage, vc9):
    functions = {}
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
            functions[name] = original[name], candidate[name]

    build, exe = ("win-2011", "bin/alice.exe") if vc9 else ("demo-2000", "alice.exe")
    compare_image(args, build, exe, functions)
    if args.dlls:
        editions = (
            [("win-2011", "bin")]
            if vc9
            else [("demo-2000", "demo"), ("disc-2000", "base")]
        )
        for edition, directory in editions:
            for module in ("fgamex86", "cgamex86"):
                compare_image(args, edition, f"{directory}/{module}.dll", functions)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--replay", action="store_true", help="compare results in the x86 emulator"
    )
    p.add_argument(
        "--dlls", action="store_true", help="also check math in the six original DLLs"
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
