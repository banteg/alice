"""Cross-check class and event metadata in Alice 1.1.2 against both Windows editions."""

import argparse
import csv
import hashlib
import io
import json
import struct
from collections import defaultdict, deque
from pathlib import Path

from mac_registry import Registry
from mac_symbols import DMG, images
from mac_virtual import catalogue
from pe_symbols import Image
from probe_pmove import ROOT, verify

MODULES = {"engine": "alice", "game": "fgamex86", "client": "cgamex86"}
COUNTS = {
    "engine": (47, 59, 242, 300),
    "game": (70, 221, 1183, 1385),
    "client": (6, 6, 118, 113),
}
PINS = json.loads((ROOT / "decomp/builds.json").read_text())
DATA = ROOT / "analysis"


def table(name):
    with (DATA / (name + ".tsv")).open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def output(name, fields, rows, folder):
    stream = io.StringIO()
    writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
    writer.writerow(fields.split())
    writer.writerows(sorted(rows))
    if folder:
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / f"mac-{name}.tsv").open("x") as out:
            out.write(stream.getvalue())
    elif stream.getvalue() != (DATA / f"mac-{name}.tsv").read_text():
        raise ValueError(f"Mac {name} table changed")


def digest(events):
    # Include the parameter format, argument list and documentation strings
    # without checking the original strings into the repository.
    rows = sorted(
        (
            e.symbol,
            e.name,
            e.flags,
            [s.hex() if s is not None else None for s in e.signature],
        )
        for e in events
    )
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def inventory(dmg):
    classes, events, addresses, summary = {}, {}, {}, []
    for variant, arch, image in images(dmg):
        group = variant.removesuffix("-debug")
        reg = Registry(image).run()
        declared = {e.symbol: e for e in reg.events.values()}
        counts = (
            len(reg.initializers),
            len(reg.classes),
            len(declared),
            sum(len(c.responses) for c in reg.classes.values()),
        )
        if counts != COUNTS[group]:
            raise ValueError(
                f"Unexpected {variant} {arch} registration counts {counts}"
            )
        if classes.setdefault(group, reg.classes) != reg.classes:
            raise ValueError(f"{variant} {arch} class, vtable or response mismatch")
        if events.setdefault(group, declared) != declared:
            raise ValueError(f"{variant} {arch} event declaration mismatch")
        addresses[variant, arch] = reg.addresses
        summary.append(
            (
                variant,
                arch,
                *counts,
                sum(len(c.virtual) for c in reg.classes.values()),
                digest(declared.values()),
            )
        )
    return classes, addresses, summary


class Windows:
    """Locate virtual handlers using the PE vtable bytes and the checked COFF names."""

    def __init__(self, group, later, refs):
        self.build = (
            "win-2011" if later else ("demo-2000" if group == "engine" else "disc-2000")
        )
        self.module = MODULES[group]
        filename = "alice.exe" if group == "engine" else self.module + ".dll"
        path = ("bin/" if later else "" if group == "engine" else "base/") + filename
        binary = (refs / self.build / path).read_bytes()
        self.image = Image(
            verify(binary, PINS[self.build]["images"][path]["sha256"], path)
        )

        def select(name):
            return (
                r
                for r in table(name)
                if (r["build"], r["module"]) == (self.build, self.module)
            )

        self.classes = {r["class"]: r for r in select("classes")}
        self.vtables = {r["table"]: r for r in select("vtables")}
        self.methods = defaultdict(list)
        for row in select("virtual-methods"):
            self.methods[int(row["address"], 16)].append(row["method"])
        self.responses = defaultdict(list)
        for row in select("responses"):
            owner = row["class"]
            slot = int(row["slot"])
            if slot != len(self.responses[owner]):
                raise ValueError(f"Missing or duplicate {owner} response slot {slot}")
            label, dispatch = self.handler(row)
            self.responses[owner].append((row["event"], label, dispatch))

    def slots(self, owner):
        vt = self.vtables[f"??_7{owner}@@6B@"]
        count = int(vt["slots"])
        addr = int(vt["address"], 16)
        data = self.image.read(addr - self.image.base, count * 4)
        entries = struct.unpack(f"<{count}I", data)
        if not all(m in self.methods for m in entries):
            raise ValueError(f"Uncatalogued {self.build} method in {owner}")
        return [(m, self.methods[m]) for m in entries]

    def handler(self, row):
        if row["target"] == "null":
            return "-", "null"
        if row["target"] != "thunk":
            return row["method"], "direct"
        owner = row["class"]
        displacement = int(row["method"].removeprefix("vtable+"), 16)
        slots = self.slots(owner)
        if displacement % 4 or displacement // 4 >= len(slots):
            raise ValueError(f"Invalid PE thunk offset in {owner}")
        _, (symbol,) = slots[displacement // 4]
        method, cls = symbol.removeprefix("?").split("@")[:2]
        return f"{cls}::{method}", row["method"]


def reorder(mac, windows, extras=()):
    """Consume each physical row once, including both CameraManager setpath slots."""
    index = defaultdict(deque)
    for slot, (event, method, dispatch) in enumerate(windows):
        index[event, method].append((slot, dispatch))
    matched = []
    for r in mac:
        choices = index[r.event, r.method]
        if not choices:
            raise ValueError(f"No corresponding response for {r}")
        matched.append(choices.popleft())
    remaining = [key for key, queue in index.items() for _ in queue]
    if sorted(remaining) != sorted(extras):
        raise ValueError(f"Unexpected extra Windows responses {remaining}")
    return matched


def comparison(groups, addresses, refs):
    classes, responses, methods = [], [], []
    for group, definitions in sorted(groups.items()):
        old, new = (Windows(group, later, refs) for later in (False, True))
        if (
            definitions.keys() != old.classes.keys()
            or definitions.keys() != new.classes.keys()
        ):
            raise ValueError(f"Class set mismatch in {group}")
        methods.extend(catalogue(group, definitions, old, new))
        for name, c in sorted(definitions.items()):
            sizes = []
            for version in (old, new):
                r = version.classes[name]
                if (c.parent, c.identifier) != (r["parent"], r["id"]):
                    raise ValueError(
                        f"{version.build} {name} inheritance or ID mismatch"
                    )
                sizes.append(int(r["size"]))
            if len(c.virtual) != len(old.slots(name)) + 1:
                raise ValueError(f"Unexpected {name} virtual table length")
            loc = [addresses[group, arch][name] for arch in ("i386", "ppc")]
            classes.append(
                (
                    group,
                    name,
                    c.parent,
                    c.identifier,
                    c.size,
                    *sizes,
                    len(c.virtual),
                    len(c.responses),
                    *(f"0x{x:08x}" for info in loc for x in info),
                )
            )
            older = reorder(c.responses, old.responses[name])
            extra = {
                "UILabel": [("dropshadow", "UILabel::SetDropShadow")],
                "UIWidget": [
                    ("highlighttextwidget", "UIWidget::LayoutHighlightTextWidget")
                ],
            }
            later = reorder(c.responses, new.responses[name], extra.get(name, ()))
            for slot, (row, (before, dispatch), (after, current)) in enumerate(
                zip(c.responses, older, later, strict=True)
            ):
                # Darwin supplies one more destructor slot after classinfo.
                expected = row.dispatch
                if expected.startswith("vtable+"):
                    offset = int(expected.removeprefix("vtable+"), 16)
                    expected = f"vtable+{offset - 4:#x}"
                if dispatch != expected:
                    raise ValueError(
                        f"{name} {slot} virtual dispatch differs from 2000"
                    )
                responses.append(
                    (group, name, slot, *row, before, dispatch, after, current)
                )
    return classes, responses, methods


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dmg", type=Path, default=DMG)
    p.add_argument("--refs", type=Path, default=ROOT / ".local/refs")
    p.add_argument("--out", type=Path, help="write fresh tables instead of comparing")
    args = p.parse_args()
    groups, addresses, summary = inventory(args.dmg)
    classes, responses, methods = comparison(groups, addresses, args.refs)
    output(
        "registry",
        "variant arch initializers classes events responses slots event_sha256",
        summary,
        args.out,
    )
    output(
        "classes",
        "module class parent id mac_bytes vc6_bytes vc9_bytes slots responses "
        "i386_init i386_info i386_factory i386_responses i386_vtable "
        "ppc_init ppc_info ppc_factory ppc_responses ppc_vtable",
        classes,
        args.out,
    )
    output(
        "responses",
        "module class slot event symbol method dispatch vc6_slot vc6_dispatch vc9_slot vc9_dispatch",
        responses,
        args.out,
    )
    output(
        "virtual",
        "module darwin win32 vc6_address vc9_address parameters vc9_method reversed uses",
        methods,
        args.out,
    )
    print(
        f"{sum(row[-1] for row in methods)} virtual slots, {len({r[:2] for r in methods})} method pairs, "
        f"{sum(row[-1] for row in methods if row[-2])} slots in reversed overload pairs"
    )
    print(
        f"{len(summary)} original Mac images, {len(classes)} classes, "
        f"{sum(row[3] for row in COUNTS.values())} response slots, "
        f"{sum(row[2] for row in COUNTS.values())} event declarations"
    )
    print(
        f"2000 sizes matched {sum(c[4] == c[5] for c in classes)}, "
        f"2000 order differed at {sum(r[2] != r[7] for r in responses)} slots, "
        f"2011 dispatch differed at {sum(r[8] != r[10] for r in responses)} slots"
    )


if __name__ == "__main__":
    main()
