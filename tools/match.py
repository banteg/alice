"""Reproduce the checked-in comparison tables without changing their baselines."""

import argparse
import csv
import difflib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from references import LOCAL, ROOT


def run(tool, *args, output=None):
    command = [sys.executable, ROOT / "tools" / (tool + ".py"), *args]
    if output is None:
        subprocess.run(command, check=True)
    else:
        with output.open("xb") as f:
            subprocess.run(command, stdout=f, check=True)


def baseline(path):
    original = ROOT / "analysis" / path.name
    if original.read_bytes() != path.read_bytes():
        diff = difflib.unified_diff(
            original.read_text().splitlines(),
            path.read_text().splitlines(),
            fromfile=str(original),
            tofile=str(path),
            lineterm="",
        )
        for _, line in zip(range(20), diff):
            print(line, file=sys.stderr)
        raise SystemExit(f"comparison changed: {path}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--jobs", type=int, default=5)
    p.add_argument(
        "--quick", action="store_true", help="only check layouts and movement"
    )
    p.add_argument("--source", type=Path, default=LOCAL / "upstream")
    p.add_argument("--refs", type=Path, default=LOCAL / "refs")
    p.add_argument("--vc9", type=Path, default=LOCAL / "vc9")
    p.add_argument(
        "--cl",
        type=Path,
        default=os.environ.get("ALICE_CL", ROOT.parent / "crimson/tools/match/cl.sh"),
    )
    a = p.parse_args()
    common = ["--cl", a.cl, "--source", a.source]
    vc9 = ["--vc9", a.vc9]
    demo = a.refs / "demo-2000"
    disc = a.refs / "disc-2000"
    remaster = a.refs / "win-2011"
    both = ["--disc", disc, "--remaster", remaster]
    out = ROOT / "build/match"
    out.mkdir(parents=True, exist_ok=True)
    for profile in [[], vc9]:
        run("check_layout", "--cl", a.cl, *profile)
    with tempfile.TemporaryDirectory(dir=out) as temp:
        tmp = Path(temp)
        for tag, inputs in [
            ("", ["--demo-dir", demo]),
            ("-disc", ["--disc", disc]),
            ("-2011", ["--remaster", remaster, *vc9]),
        ]:
            prefix = "pmove" + tag
            run(
                "probe_pmove",
                *common,
                *inputs,
                "--inferred",
                tmp / (prefix + "-inferred.tsv"),
                output=tmp / (prefix + ".tsv"),
            )
        if not a.quick:
            run("compare_paks", *both, output=tmp / "textures.tsv")
            survey = tmp / "survey"
            try:
                run(
                    "survey",
                    *common,
                    "--demo",
                    demo,
                    *both,
                    *vc9,
                    "--jobs",
                    str(a.jobs),
                    "--out",
                    survey,
                )
            finally:
                for log in survey.glob("*.log"):
                    shutil.copyfile(log, out / log.name)
            # Retain diagnostics from failed or interrupted builds, but retire
            # the previous failure log once this exact unit compiles again.
            with (survey / "units.tsv").open() as units:
                for row in csv.DictReader(units, delimiter="\t"):
                    if row["status"] == "compiled" and row["module"] != "renderer.lib":
                        profile = "vc9" if row["build"] == "win-2011" else "vc6"
                        log = f"{profile}-{row['module']}-{row['unit']}.log"
                        (out / log).unlink(missing_ok=True)
            run("pair_candidates", survey, output=tmp / "pairs.tsv")
            for path in survey.glob("*.tsv"):
                path.rename(tmp / path.name)
        results = sorted(tmp.glob("*.tsv"))
        for path in results:
            path.replace(out / path.name)
        for path in results:
            if path.name != "candidates.tsv":
                baseline(out / path.name)
        print(
            "Verified",
            sum(p.name != "candidates.tsv" for p in results),
            "comparison tables",
        )


if __name__ == "__main__":
    main()
