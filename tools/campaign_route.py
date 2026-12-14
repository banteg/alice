"""Cross-check the campaign fixture against both pinned sets of client demos."""

import argparse
import csv
from pathlib import Path

from playtest import MAPS
from recordings import ARCHIVES, SETS, compare, expected, sources
from session import SCRIPTS, require, vector


def level(target):
    return target.partition("$")[0]


def route():
    with (SCRIPTS / "campaign.tsv").open() as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    require(
        len(MAPS) == len(set(MAPS)) == 36
        and len(rows) == 39
        and rows[0]["destination"] == "gvillage"
        and rows[-1]["destination"] == "qlair$qlair_start1"
        and {level(r["destination"]) for r in rows} == set(MAPS),
        "Incomplete campaign",
    )
    return rows


def arrivals(text, name, packets):
    """Pair each decoded trail sample with its original snapshot header."""
    compare(text, name, packets)
    samples = iter(line for line in text.splitlines() if line.startswith("TRAIL "))
    states = []
    for packet in packets:
        _, kind, seq, value, *_ = packet.split()
        if kind == "state":
            require(not states or states[-1][1], f"Empty state in {name}")
            states.append((value.removeprefix("maps/").removesuffix(".bsp"), None))
            continue
        sample = dict(p.split("=", 1) for p in next(samples, "").split()[1:])
        require(
            (sample.get("seq"), sample.get("time")) == (seq, value),
            f"Missing or out-of-order trail in {name} at sequence {seq}",
        )
        for key in ("origin", "velocity", "angles"):
            vector(sample, key)
        if states[-1][1] is None:
            states[-1] = (states[-1][0], sample)
    require(
        states and states[-1][1] and next(samples, None) is None,
        f"Incomplete or extra trail in {name}",
    )
    return states


def verify(trails, archives=ARCHIVES):
    rows = route()
    routes = {group: [] for group in SETS}
    for name, data in sources(archives, set()):
        group = next(g for g in SETS if name.startswith(g))
        visits = routes[group]
        text = (trails / f"{name}.log").read_text(errors="replace")
        packets, _ = expected(data)
        states = arrivals(text, name, packets)
        for i, (target, first) in enumerate(states):
            # Both segmented runs start at 1300 ms. Map changes in these
            # archives have a new gamestate and a first snapshot at 1000 ms.
            # Ignore file starts and reloads at other times.
            if i == 0:
                if name != group + "1":
                    continue
                require(
                    target == "gvillage" and first["time"] == "1300", "Missing New Game"
                )
            else:
                if first["time"] != "1000":
                    continue
                require(
                    visits and level(visits[-1][0]) == level(states[i - 1][0]),
                    f"Broken campaign chain in {name}",
                )
            visits.append((target, vector(first), name))
    for group, visits in routes.items():
        require(len(visits) == len(rows), f"{group} has {len(visits)} visits")
        for i, (row, visit) in enumerate(zip(rows, visits), 1):
            require(
                visit == (row["destination"], vector(row), row[group]),
                f"{group} visit {i} differs from fixture: {visit}",
            )
        print(
            f"PASS {group}: {len(visits)} visits, {len(visits) - 1} exits, {len(MAPS)} maps"
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "trails", type=Path, help="Edition directory with all 105 automation logs"
    )
    p.add_argument("--archives", type=Path, default=ARCHIVES)
    args = p.parse_args()
    verify(args.trails, args.archives)
