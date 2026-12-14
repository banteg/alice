"""Estimate passive Will gain from the client snapshots in just campaign-reference."""

import argparse
from collections import Counter
from itertools import groupby
from pathlib import Path

from campaign_route import arrivals
from recordings import ARCHIVES, SETS, expected, sources
from session import require


def pulses(text):
    """Yield visible gains each second, with gaps between usable stretches."""
    previous = None
    for line in text.splitlines():
        if line.startswith("DEMO state"):
            previous = None
        if not line.startswith("TRAIL "):
            continue
        sample = dict(word.split("=", 1) for word in line.split()[1:])
        time = int(sample["time"])
        will = int(sample["mana"])
        playing = int(sample["health"]) > 0 and sample["cinematic"] == "0"
        valid = playing and 0 < will < 95
        if previous and valid and time - previous[0] == 50:
            delta = will - previous[1]
            if not 0 <= delta < 5 or (delta and time % 1000):
                yield None
            elif time % 1000 == 0:
                yield delta
        else:
            yield None
        previous = (time, will) if valid else None


def gains(text):
    """Exclude both boundary seconds and retain at least five in the middle."""
    for valid, group in groupby(pulses(text), key=lambda delta: delta is not None):
        if valid:
            window = list(group)
            if len(window) >= 7:
                yield from window[1:-1]


def measure(trails, archives):
    changes = {group: Counter() for group in SETS}
    files = Counter()
    for name, data in sources(archives, set()):
        text = (trails / f"{name}.log").read_text(errors="replace")
        packets, _ = expected(data)
        arrivals(text, name, packets)
        group = next(g for g in SETS if name.startswith(g))
        counts = Counter(gains(text))
        if counts:
            changes[group].update(counts)
            files[group] += 1
    for group, counts in changes.items():
        total = counts.total()
        require(total, f"No comparable intervals for {group}")
        gain = sum(counts.elements())
        print(
            f"{group} · {files[group]} recordings · {gain} Will in {total} s "
            f"({gain / total:.3f}/s) · gains {dict(sorted(counts.items()))}"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "trails", type=Path, nargs="?", default=Path("build/trails/disc-2000")
    )
    parser.add_argument("--archives", type=Path, default=ARCHIVES)
    args = parser.parse_args()
    measure(args.trails, args.archives)
