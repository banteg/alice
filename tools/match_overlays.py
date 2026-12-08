"""Source-only adjustments for object comparisons. Never applied to the port."""

import csv
import re
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from probe_pmove import ROOT, u32, verify

import overlays


def game_date(dll):
    """Infer the compilation day from the COFF link timestamp alone."""
    pe = u32(dll, 60)
    if dll[pe : pe + 4] != b"PE\0\0":
        raise ValueError("Missing PE header")
    # A fixed offset reproduces all three dates without depending on host
    # time zone, locale or current time. It cannot tell us where cl ran.
    day = datetime.fromtimestamp(u32(dll, pe + 8), timezone(timedelta(hours=-6)))
    month = [
        "Jan",
        "Feb",
        "Mar",
        "Apr",
        "May",
        "Jun",
        "Jul",
        "Aug",
        "Sep",
        "Oct",
        "Nov",
        "Dec",
    ][day.month - 1]
    return f'"{month} {day.day:2d} {day.year}"'.encode("ascii")


def player_date(stage, dll, previous=b"__DATE__"):
    date = game_date(dll)
    path = stage / "src/fgame/player.cpp"
    data = path.read_bytes()
    old = b"GAMEVERSION, " + previous + b" );"
    if data.count(old) != 1:
        raise ValueError(f"Unexpected game version in {path}")
    path.write_bytes(data.replace(old, b"GAMEVERSION, " + date + b" );"))
    return date


def constructors(root):
    # VC6 rejects explicit instantiation of constructors and destructors.
    # Whole-class instantiation would also request unsupported operators on
    # EventVar and EventArgDef. Specialize only the requested functions using
    # the original bodies, retaining the surrounding project conditionals.
    header = (root / "common/container.h").read_bytes()
    path = root / "common/container.cpp"

    def specialize(match):
        name, method = match.groups()
        body = header.split(b"Container<Type>::" + method + b"() ", 1)[1]
        body = body[: body.index(b"}") + 1]
        if body.count(b"{") != 1 or b"FreeObjectList();" not in body:
            raise ValueError("Changed Container constructor or destructor")
        return b"template <> " + name + b"::" + method + b"() " + body

    updated, count = re.subn(
        rb"^template (Container<.+?>)::(~?Container)\(\);$",
        specialize,
        path.read_bytes(),
        flags=re.MULTILINE,
    )
    if count != 56:
        raise ValueError(f"Expected 56 Container specializations, got {count}")
    path.write_bytes(updated)


def vc6_string_calls(root):
    # VC6 /FAcs listings map individual call offsets to the pinned source
    # lines. Even a single shader parser uses both comparison families.
    # Several calls share one line, so check both totals after substitution.
    totals = [0, 0]
    with (ROOT / "decomp/vc6-string-calls.tsv").open() as table:
        for row in csv.DictReader(table, delimiter="\t"):
            path = root / row["file"]
            lines = path.read_bytes().splitlines(keepends=True)
            for i, function in enumerate(("_stricmp", "_strnicmp")):
                if row[function] == "-":
                    continue
                old = (b"Q_stricmp(", b"Q_stricmpn(")[i]
                new = function.encode() + b"("
                for num in row[function].split(","):
                    index = int(num) - 1
                    if old not in lines[index]:
                        raise ValueError(f"Expected {old!r} at {path}:{num}")
                    totals[i] += lines[index].count(old)
                    lines[index] = lines[index].replace(old, new)
            path.write_bytes(b"".join(lines))
    if totals != [175, 6]:
        raise ValueError(f"Unexpected CRT string comparison counts {totals}")


def vc6_compatibility(stage, sdk):
    """Prepare the shared 2000 sources, initially with disc response tables."""
    root = stage / "src"
    # The call inventory addresses lines in the pinned, unmodified tree.
    vc6_string_calls(root)
    constructors(root)
    overlays.apply_to(root, "match/vc6")
    if sdk:
        # The legacy compiler's headers predate XInput. Add only that one
        # declaration header, keeping all other Win32 types from VC6.
        source = sdk / "WinSDK/Include/Xinput.h"
        (root / "win32/xinput.h").write_bytes(
            verify(
                source.read_bytes(),
                "b80d9017fbe64703b986c37678a767d19c11e3bcffd89b5c297bafd922c01519",
                source.name,
            )
        )
        overlays.apply_to(root, "match/vc6-xinput.patch")


@contextmanager
def demo_interfaces(stage):
    originals = overlays.apply_to(stage / "src", "match/demo-interfaces.patch")
    try:
        yield
    finally:
        for path, data in originals.items():
            path.write_bytes(data)
