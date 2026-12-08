"""Evidence for both Queen encounters and the handoff from play to credits."""

import math
import re
from itertools import pairwise
from zipfile import ZipFile

from check_movies import contents, verify
from playtest import snapshots
from session import archive_sample, require, vector


def check_queens(section, checkpoint):
    before, saved, after = section.partition(f"ARCHIVE write slot={checkpoint} ")
    require(saved, "Missing Queen checkpoint")
    entry = archive_sample(section, "write", checkpoint)
    require(
        entry["health"] == entry["mana"] == "100"
        and math.dist(vector(entry), (-1080, 3928, 893.5)) < 1,
        f"Expected a full refill at the second arena: {entry}",
    )
    cut = re.findall(
        r"^TRIGGER time=(\d+) entity=\d+ model=\*18 thread=QLair_Cinema1$",
        before,
        re.MULTILINE,
    )
    wounded = re.findall(
        r"^QUEEN time=(\d+) entity=(\d+) model=models/c_queen1\.tik state=PAIN_TO_WOUNDED health=([\d.]+)$",
        before,
        re.MULTILINE,
    )
    require(
        len(cut) == len(wounded) == 1, "Missing the throne scene or the wounded Queen"
    )
    when, queen, hp = wounded[0]
    hits = re.findall(
        rf"^DAMAGE time=(\d+) entity={queen} model=models/c_queen1\.tik amount=[\d.]+ health=(-?[\d.]+)$",
        before,
        re.MULTILINE,
    )
    require(
        hits
        and 0 < float(hp) <= 1100
        and float(hits[-1][1]) <= 0
        and int(cut[0]) <= int(hits[0][0]) < int(when) < int(hits[-1][0]),
        "The first Queen did not fall in combat",
    )
    # Network coordinates of the Queen on the tentacle are local to her tag.
    world = re.findall(
        rf"^MODEL frame=\d+ entity={queen} parent=(\d+) .* world=([\d.,-]+) name=models/c_queen1\.tik$",
        before,
        re.MULTILINE,
    )
    require(
        world
        and len({parent for parent, _ in world}) == 1
        and world[0][0] != "1023"
        and len({origin for _, origin in world}) >= 2,
        "Missing movement of the attached Queen",
    )
    refills = re.findall(
        r"^FULL_STATS time=(\d+) health=100 mana=100$", before, re.MULTILINE
    )
    require(
        len(refills) == 4
        and int(hits[-1][0]) < int(refills[2]) < int(refills[3]) < int(entry["time"]),
        "Missing the scripted refills between battles",
    )
    platforms = re.findall(
        r"^TRIGGER time=\d+ entity=\d+ model=\*(\d+) thread=MoveQueen(\d+)$",
        after,
        re.MULTILINE,
    )
    require(
        platforms
        == [
            ("27", "4"),
            ("21", "1"),
            ("20", "1"),
            ("22", "2"),
            ("23", "2"),
            ("24", "3"),
        ],
        f"Unexpected Queen platform crossings: {platforms}",
    )

    # ai/c_queen2.st starts the death animation at 1000. The actor removes
    # itself at its end, so waiting for a zero-health damage event would miss it.
    states = re.findall(
        r"^QUEEN time=(\d+) entity=(\d+) model=models/c_q2_body\.tik state=(START_DEATH|DEATH) health=(-?[\d.]+)$",
        after,
        re.MULTILINE,
    )
    require(
        [s[2] for s in states] == ["START_DEATH", "DEATH"],
        "Missing final death sequence",
    )
    start, end = states
    hits = re.findall(
        rf"^DAMAGE time=(\d+) entity={start[1]} model=models/c_q2_body\.tik amount=[\d.]+ health=(-?[\d.]+)$",
        after,
        re.MULTILINE,
    )
    require(
        hits
        and float(hits[0][1]) > 1000 >= float(hits[-1][1])
        and start[1] == end[1]
        and float(start[3]) <= 1000
        and int(entry["time"])
        < int(hits[0][0])
        < int(hits[-1][0])
        <= int(start[0])
        < int(end[0]),
        "Final Queen combat did not reach the death threshold",
    )
    return int(end[0])


def check_essences(active, checkpoint_time):
    # There are four large essences around the second arena. This route
    # crosses three of them on the way from the south to the north bank.
    refills = [
        curr
        for prev, curr in pairwise(active)
        if int(curr["time"]) > checkpoint_time
        and int(prev["health"]) < int(curr["health"])
    ]
    banks = [(-120, 3784, 912), (960, 4896, 904), (-16, 5768, 972)]
    require(
        len(refills) == len(banks)
        and all(
            r["health"] == "100" and math.dist(vector(r), pos) < 48
            for r, pos in zip(refills, banks, strict=True)
        ),
        "Expected three large essences on the banks of the Queen's arena",
    )


def check_credits(section, expected):
    verify(section, "ending", expected)
    _, movie, tail = section.partition("trFMV::play(), playing ending.roq\n")
    require(movie and "Playing mp3\n" in tail, "Missing ending or soundtrack")
    markers = [
        marker or action
        for marker, action in re.findall(
            r"^(?:(ROQ end|MENU (?:forced|return)=\w+)|INPUT frame=\d+ (?!capture )(.+)$)",
            tail,
            re.MULTILINE,
        )
    ]
    require(
        markers
        == [
            "sample ending",
            "ROQ end",
            "MENU forced=main",
            "MENU forced=credits",
            "sample credits",
            "down Escape",
            "MENU return=main",
            "up Escape",
            "sample main-menu",
        ],
        f"Unexpected credits sequence: {markers}",
    )
    rows = snapshots(tail)
    frames, fps, _ = expected
    duration = math.ceil(frames * 1000 / (50 * fps))
    playing = [r for r in rows if r["client"] == "9"]
    require(
        playing
        and abs(len(playing) - duration) <= 1
        and rows[: len(playing)] == playing
        and all(r["server"] == "0" for r in rows),
        "The ending movie was interrupted",
    )
    labels = {
        label: frame
        for frame, label in re.findall(
            r"^INPUT frame=(\d+) sample (ending|credits|main-menu)$", tail, re.MULTILINE
        )
    }
    index = {r["frame"]: r for r in rows}
    require(
        set(labels) == {"ending", "credits", "main-menu"}
        and labels["ending"] in index
        and index[labels["ending"]]["client"] == "9"
        and int(labels["ending"]) < int(labels["credits"]) < int(labels["main-menu"])
        and all(
            r and (r["client"], r["menu"], r["gui"]) == ("1", "1", "1")
            for r in (
                index.get(labels["credits"]),
                index.get(labels["main-menu"]),
                rows[-1],
            )
        ),
        "Ending, credits or main menu absent at the recorded input ticks",
    )


def check_ending(section, active, checkpoint, media):
    death = check_queens(section, checkpoint)
    check_essences(active, int(archive_sample(section, "write", checkpoint)["time"]))
    require(
        # The server shuts down on the next 50 ms tick, ten seconds after DEATH.
        int(active[-1]["time"]) + 50 == death + 10000,
        "Expected ten seconds of live play after the death sequence",
    )
    with ZipFile(media / "base/pak3.pk3") as pack:
        check_credits(section, contents(pack.read("video/ending.roq")))
