"""Reconcile the native build with the release projects, renderer audit and map inventory."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SCOPE = ROOT / "progress/scope.json"


def table(name):
    with (ROOT / "analysis" / name).open() as f:
        yield from csv.DictReader(f, delimiter="\t")


def inventory(build):
    modules = {"fgamex86": "game", "cgamex86": "client", "alice": "engine"}
    original = Counter(
        (modules[r["module"]], r["unit"])
        for r in table("units.tsv")
        if r["build"] == "win-2011" and r["module"] in modules
    )
    platform = Counter({k: n for k, n in original.items() if k[1].startswith("win_")})
    compiled = Counter()
    groups = Counter()
    for row in json.loads((build / "compile_commands.json").read_text()):
        src = Path(row["file"])
        if not src.is_relative_to(build / "source"):
            continue
        obj = Path(row["directory"]) / row["output"]
        if not obj.is_file() or obj.stat().st_size == 0:
            raise ValueError(f"Missing object for {src}")
        project = obj.relative_to(build / "CMakeFiles").parts[0].removesuffix(".dir")
        compiled[project, src.name] += 1
        if project == "engine":
            group = {"common": "Interface", "renderer": "Renderer"}.get(
                src.parent.name, "Engine"
            )
        else:
            group = {"game": "Game", "client": "Client"}[project]
        groups[group] += 1
    if compiled + platform != original:
        raise ValueError((original - platform - compiled, compiled - original))
    groups["Win32"] = platform.total()
    sections = list(table("renderer.tsv"))
    reference = Counter(r["result"] for r in sections)
    resolved = Counter(r["resolved_result"] for r in sections)
    levels = []
    for folder in ("disc-2000/base", "win-2011/bin/base"):
        with ZipFile(ROOT / ".local/refs" / folder / "pak0.pk3") as pak:
            names = sorted(
                Path(n).stem for n in pak.namelist() if n.lower().endswith(".bsp")
            )
        if not names or (levels and levels != names) or len(names) != len(set(names)):
            raise ValueError(f"Unexpected map inventory in {folder}")
        levels = names
    return {
        "projects": dict(groups.most_common()),
        "renderer": dict(reference),
        "resolved": dict(resolved),
        "local_labels": sum(int(r["local_labels"]) for r in sections),
        "maps": levels,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--write", action="store_true")
    args = p.parse_args()
    data = inventory(ROOT / "build/port")
    if args.write:
        SCOPE.write_text(json.dumps(data, indent=2) + "\n")
    elif data != json.loads(SCOPE.read_text()):
        raise SystemExit(
            "Inventory changed. Inspect before regenerating progress/scope.json."
        )
    print(data["projects"], data["renderer"], len(data["maps"]), "maps")
