"""Compare the two proposed FAKK 42 sphere-light layouts against map data.

Usage: python3 tools/check_lights.py /path/to/alice_demo.exe

Accepts the Windows demo ZIP self-extractor or a PK3. Nothing is run or
extracted to disk. All offsets are bytes from the start of a 60-byte record.
"""

import argparse
import io
import re
import struct
import zipfile
from collections import Counter
from contextlib import ExitStack


def find_leaf(point, planes, nodes):
    index = 0
    for _ in range(len(nodes) + 1):
        if index < 0:
            return -1 - index
        plane, front, back = nodes[index]
        a, b, c, dist = planes[plane]
        x, y, z = point
        # The demo's compiler assigns points exactly on the plane to the back.
        index = front if a * x + b * y + c * z > dist else back
    raise ValueError("Cycle in BSP nodes")


def check(data):
    if len(data) < 172 or struct.unpack_from("<4sI", data) != (b"FAKK", 42):
        raise ValueError("Expected a FAKK 42 map")

    def lump(index):
        start, size = struct.unpack_from("<II", data, 12 + index * 8)
        if start + size > len(data):
            raise ValueError(f"Truncated lump {index}")
        return data[start : start + size]

    planes = list(struct.iter_unpack("<4f", lump(1)))
    nodes = list(struct.iter_unpack("<Iii24x", lump(9)))
    records = Counter()
    counts = Counter()
    for row in struct.iter_unpack("<3f16xii20xf", lump(17)):
        origin = row[:3]
        leaf = find_leaf(origin, planes, nodes)
        counts["spheres"] += 1
        counts["leaf_28"] += row[3] == leaf
        counts["leaf_32"] += row[4] == leaf
        if row[5] != 0:
            records[origin, row[5]] += 1

    # Preserve multiplicities when several lights share an origin.
    entities = Counter()
    for block in re.findall(r"\{([^{}]*)\}", lump(14).decode("latin-1")):
        fields = dict(re.findall(r'"([^"]*)"\s+"([^"]*)"', block))
        if fields.get("classname") == "light" and "cap" in fields:
            origin = tuple(map(float, fields["origin"].split()))
            entities[origin, float(fields["cap"])] += 1
    counts["nonzero_56"] = sum(records.values())
    counts["cap_keys"] = sum(entities.values())
    counts["cap_matches"] = sum((records & entities).values())
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    args = parser.parse_args()
    columns = ["spheres", "leaf_28", "leaf_32", "nonzero_56", "cap_keys", "cap_matches"]
    totals = Counter()

    def report(name, counts):
        print(name, *(counts[key] for key in columns), sep="\t")

    try:
        with ExitStack() as stack:
            pak = stack.enter_context(zipfile.ZipFile(args.archive))
            if "demo/pak0.pk3" in pak.namelist():
                nested = io.BytesIO(pak.read("demo/pak0.pk3"))
                pak = stack.enter_context(zipfile.ZipFile(nested))
            maps = sorted(n for n in pak.namelist() if n.lower().endswith(".bsp"))
            if not maps:
                parser.error("No BSP maps in archive")
            print("map", *columns, sep="\t")
            for name in maps:
                counts = check(pak.read(name))
                report(name, counts)
                totals.update(counts)
    except (
        OSError,
        ValueError,
        IndexError,
        KeyError,
        struct.error,
        zipfile.BadZipFile,
    ) as exc:
        parser.error(str(exc))
    report("total", totals)


if __name__ == "__main__":
    main()
