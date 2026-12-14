"""Rebuild one 2011 renderer unit, optionally substituting an experimental source file."""

import argparse
import os
import tempfile
from pathlib import Path

from probe_pmove import ROOT, coff
from references import LOCAL
from survey import (
    archive_members,
    compile_project,
    load,
    loading_headers,
    project,
)
from workspace import stage_sources

import overlays


def first_delta(left, right):
    return next(
        (i for i, (a, b) in enumerate(zip(left, right)) if a != b),
        min(len(left), len(right)),
    )


def report(original, rebuilt, unit):
    compiler = 0x00847809 if unit.endswith(".cpp") else 0x00837809
    before, _ = coff(original, compiler)
    after, _ = coff(rebuilt, compiler)
    resolved, _ = coff(original, compiler, resolve_labels=True)
    candidate, _ = coff(rebuilt, compiler, resolve_labels=True)
    same = 0
    for name, (blob, refs) in before.items():
        if name not in after:
            print(name, "missing")
            continue
        other, targets = after[name]
        if blob != other:
            i = first_delta(blob, other)
            print(name, f"code +{i:#x}, original {len(blob)} B, rebuilt {len(other)} B")
            print("  original", blob[i : i + 16].hex(" "))
            print("  rebuilt ", other[i : i + 16].hex(" "))
        elif refs != targets:
            i = first_delta(refs, targets)
            print(
                name,
                "first relocation difference",
                refs[i : i + 1],
                "vs",
                targets[i : i + 1],
                "(same local targets)" if resolved[name] == candidate[name] else "",
            )
        elif resolved[name] != candidate[name]:
            raise ValueError(f"{name} has identical names but different local targets")
        else:
            same += 1
    for symbol in sorted(after.keys() - before.keys()):
        print(symbol, "added")
    print(
        f"{unit}: {same}/{len(before)} original code contributions equal including relocation tuples"
    )
    matches = sum(body == candidate.get(name) for name, body in resolved.items())
    print(f"{unit}: {matches}/{len(before)} equal after resolving local label targets")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("unit", help="member stem, e.g. tr_shadows")
    p.add_argument(
        "--replay",
        action="store_true",
        help="Run the reviewed scheduling differences in the x86 emulator",
    )
    p.add_argument(
        "--candidate", type=Path, help="local replacement for this one source file"
    )
    p.add_argument("--source", type=Path, default=LOCAL / "upstream")
    p.add_argument("--remaster", type=Path, default=LOCAL / "refs/win-2011")
    p.add_argument("--vc9", type=Path, default=LOCAL / "vc9")
    p.add_argument(
        "--cl",
        type=Path,
        default=os.environ.get("ALICE_CL", ROOT.parent / "crimson/tools/match/cl.sh"),
    )
    args = p.parse_args()
    library = load(args.remaster, "win-2011", "lib/renderer.lib")
    members = dict(archive_members(library))
    name = args.unit + ".obj"
    if name not in members:
        p.error(f"no renderer object {name}")
    args.jobs = 1
    args.out = ROOT / "build/renderer" / args.unit
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        stage_sources(args.source, stage)
        overlays.apply_to(stage / "src", "match/renderer")
        matches = [
            rel
            for rel, _ in project(stage, "alice", True)
            if Path(rel).stem == args.unit
        ]
        if len(matches) != 1:
            p.error(f"expected one Win32 source for {name}, got {matches}")
        original = members[name]
        loading_headers(args.source, stage, args.remaster)
        if args.candidate:
            (stage / "vs2008" / matches[0]).write_bytes(args.candidate.read_bytes())
        [(unit, rebuilt)] = compile_project(args, stage, "alice", True, unit=args.unit)
        if rebuilt is None:
            raise SystemExit(f"compilation failed, see {args.out}")
        (args.out / "original.obj").write_bytes(original)
        (args.out / "rebuilt.obj").write_bytes(rebuilt)
        report(original, rebuilt, unit)
        if args.replay:
            from replay_renderer import replay

            replay(original, rebuilt, unit)


if __name__ == "__main__":
    main()
