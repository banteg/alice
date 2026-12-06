"""Pair the two Windows builds by source unit and COFF name after a survey.

Reads a combined candidates.tsv. Repeated inline or template bodies at the
same address pair count once per image. Names are hypotheses for review.
"""

import csv
import sys
from collections import defaultdict
from pathlib import Path


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: pair_candidates.py SURVEY_DIR > pairs.tsv")
    rows = defaultdict(dict)
    with (Path(sys.argv[1]) / "candidates.tsv").open() as src:
        for row in csv.DictReader(src, delimiter="\t"):
            if row["result"].startswith("0x"):
                index = rows[row["build"], row["module"]]
                key = row["unit"], row["symbol"]
                if key in index:
                    raise ValueError(f"ambiguous source identity: {key}")
                index[key] = row["result"], int(row["fixed"])
    out = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    out.writerow(
        [
            "reference",
            "module",
            "va_2000",
            "va_2011",
            "min_fixed",
            "aliases",
            "unit",
            "representative_symbol",
        ]
    )
    for mod, ref in [
        ("fgamex86", "disc-2000"),
        ("cgamex86", "disc-2000"),
        ("alice", "demo-2000"),
    ]:
        a, b = rows[ref, mod], rows["win-2011", mod]
        if not a or not b:
            raise ValueError(f"missing candidates for {mod}")
        pairs = defaultdict(list)
        for key in a.keys() & b.keys():
            left, right = a[key], b[key]
            pairs[left[0], right[0]].append((-min(left[1], right[1]), key))
        strong = 0
        for (left, right), entries in sorted(pairs.items()):
            neg, (unit, symbol) = min(entries)
            strong += -neg >= 128
            out.writerow([ref, mod, left, right, -neg, len(entries), unit, symbol])
        lefts = {i for i, _ in pairs}
        rights = {i for _, i in pairs}
        print(
            mod,
            len(pairs),
            "pairs,",
            len(lefts),
            "of",
            len({v[0] for v in a.values()}),
            "2000 starts,",
            len(rights),
            "of",
            len({v[0] for v in b.values()}),
            "2011 starts,",
            strong,
            "with >=128 fixed bytes on each side",
            file=sys.stderr,
        )


if __name__ == "__main__":
    main()
