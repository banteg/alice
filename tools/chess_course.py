"""Check the two Pale Realm puzzles against the path nodes in the retail BSP."""

import math
import re
import struct
from itertools import groupby, pairwise
from zipfile import ZipFile

from session import require, vector

# Scripted knight moves can visit more than one path node per key press.
# Preserve the second visit to square 16, which enables a different next move.
COURSES = {
    "bishop": (
        1,
        2,
        3,
        5,
        10,
        14,
        19,
        24,
        30,
        25,
        31,
        26,
        22,
        16,
        12,
        7,
        13,
        18,
        23,
        28,
        34,
    ),
    "knight": (9, 14, 13, 3, 2, 1, 4, 11, 16, 15, 16, 24, 25, 26, 22, 23, 28, 30, 31),
}


def path_nodes(media):
    with ZipFile(media / "base/pak0.pk3") as pack:
        bsp = pack.read("maps/wchess1.bsp")
    offset, size = struct.unpack_from("<II", bsp, 12 + 8 * 14)
    nodes = {piece: {} for piece in COURSES}
    for entity in re.findall(
        r"\{([^{}]*)\}", bsp[offset : offset + size].decode("latin1")
    ):
        fields = dict(re.findall(r'"([^"]+)"\s*"([^"]*)"', entity))
        path = re.fullmatch(r"(bishop|knight)(\d+)_path", fields.get("targetname", ""))
        if path:
            piece, index = path.groups()
            point = tuple(map(float, fields["origin"].split()))
            nodes[piece][int(index)] = point
    return nodes


def course(states, nodes):
    visited = []
    for state in states:
        origin = vector(state)
        # Squares are 128 units apart. Allow the player's step away
        # from the center while pressing a directional trigger.
        for index, point in nodes.items():
            if math.dist(origin, point) <= 25:
                visited.append(index)
                break
    return tuple(square for square, _ in groupby(visited))


def check_boards(section, active, nodes):
    before_exit = section.partition("EXIT request ")[0]
    events = re.findall(r"^CHESS time=(\d+) active=([01])$", before_exit, re.MULTILINE)
    require(
        [v for _, v in events] == ["1", "0", "1", "0"],
        f"Expected both chess puzzles, got {events}",
    )
    times = [int(t) for t, _ in events]
    require(all(a < b for a, b in pairwise(times)), "Unordered chess puzzle events")
    for i, (piece, expected) in enumerate(COURSES.items()):
        start, stop = times[2 * i : 2 * i + 2]
        states = (state for state in active if start <= int(state["time"]) <= stop)
        path = course(states, nodes[piece])
        require(path == expected, f"Unexpected {piece} course: {path}")
