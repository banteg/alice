"""Check additional link operands against independently decoded C++ metadata."""

import csv
from collections import defaultdict

from call_targets import check_body
from link_audit import Evidence, anchors

HEADER = [
    "build",
    "module",
    "address",
    "bytes",
    "entry_via",
    "unit",
    "symbol",
    "targets",
]
STEPS = ("search", "call", "registration", "virtual", "api", "metadata")


def union(spans):
    end = total = 0
    for start, size in sorted(spans):
        total += max(0, start + size - max(start, end))
        end = max(end, start + size)
    return total


class Metadata:
    """Per-image external symbols. No call votes or inferred data addresses."""

    def __init__(self):
        self.addresses = {}
        self.entries = {}
        self.initializers = set()

    def bind(self, name, address, *, entry=None):
        if (
            not name
            or not address
            or self.addresses.setdefault(name, address) != address
        ):
            raise ValueError(f"Conflicting metadata for {name} at {address:#x}")
        if entry:
            self.entries.setdefault(name, entry)

    def compare(self, located, called, definitions, parts, fixups):
        """Retry unresolved comparisons only. The address book stays fixed."""
        text = parts[b".text"]
        prior = anchors(located, parts)
        resolve = anchors(located, parts, self.addresses)
        seen = set()

        def compare(copies, address, via):
            # A registered method can occur inline in several objects. Like
            # the first registration check, require every copy to agree.
            strengthened = set()
            for body in copies:
                if not 0 <= address - text.start <= len(text.raw) - len(body.code):
                    return
                targets = {}
                for ref in body.refs:
                    name = ref.symbol.name
                    if ref.symbol.storage != 2 or name not in self.addresses:
                        continue
                    actual = ref.target(body.code, address, text.raw, text.start)
                    grade, known = prior(body, address, ref, actual)
                    if grade == Evidence.CHANGED_DATA:
                        return
                    if known is not None:
                        continue
                    if actual != self.addresses[name]:
                        if via == "search":
                            raise ValueError(
                                f"{body.entry.name} contradicts {name} at {address:#x}"
                            )
                        return
                    targets[name] = actual
                # Never use a table to certify instructions that supplied
                # its address or populated its entries at startup.
                if targets and any(
                    lo < address + len(body.code) and address < hi
                    for lo, hi in self.initializers
                ):
                    return
                if (
                    not targets
                    or check_body(body, address, text, resolve, fixups) != "equal"
                ):
                    return
                strengthened.add((len(body.code), tuple(sorted(targets.items()))))
            if len(strengthened) != 1:
                return
            ((size, bindings),) = strengthened
            if (address, size) in seen:
                return
            seen.add((address, size))
            example = min(copies, key=lambda f: f.unit)
            yield [
                f"0x{address:08x}",
                size,
                via,
                example.unit,
                example.entry.name,
                " ".join(f"{name}=0x{target:08x}" for name, target in bindings),
            ]

        for body, address in located:
            yield from compare([body], address, "search")
        for body, target in called:
            if target.evidence == "unresolved":
                yield from compare([body], target.address, "call")
        for name, via in sorted(self.entries.items()):
            if name in definitions:
                yield from compare(definitions[name], self.addresses[name], via)


def summarize(stages):
    """Count each start once per image, independently of the union of bytes."""
    cumulative = set()
    starts = size = 0
    for name in STEPS:
        spans = stages.get(name, set())
        cumulative.update(spans)
        count, length = len({a for a, _ in cumulative}), union(cumulative)
        yield [name, len(spans), count - starts, length - size, count, length]
        starts, size = count, length


def coverage(out):
    """Join only successful, full-body comparisons. Exclude renderer.lib overlap."""
    stages = defaultdict(lambda: defaultdict(set))
    for source, step, field in (
        ("candidates", "search", "result"),
        ("callees", "call", "address"),
        ("classes", "registration", "factory"),
        ("responses", "registration", "callback"),
        ("virtual-methods", "virtual", "address"),
        ("dll-api", "api", "address"),
        ("string-exports", "api", "address"),
        ("metadata", "metadata", "address"),
    ):
        with (out / (source + ".tsv")).open() as stream:
            for row in csv.DictReader(stream, delimiter="\t"):
                if row["module"] == "renderer.lib":
                    continue
                build = row["build"]
                image = stages[build, row["module"]]
                if step == "search" and row["link_evidence"] not in (
                    "fixed",
                    "anchored",
                ):
                    continue
                if (
                    step in ("registration", "virtual", "api")
                    and row["body_check"] != "equal"
                ):
                    continue
                length = int(row.get("body_bytes", row.get("bytes")))
                image[step].add((int(row[field], 16), length))
    with (out / "confirmed.tsv").open("w") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(
            [
                "build",
                "module",
                "step",
                "spans",
                "added_starts",
                "added_bytes",
                "cumulative_starts",
                "cumulative_bytes",
            ]
        )
        for key, steps in sorted(stages.items()):
            for row in summarize(steps):
                writer.writerow([*key, *row])
