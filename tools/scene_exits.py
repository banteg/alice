"""Observe scene exits on the original maps with and without file corrections."""

import itertools
import re
from typing import NamedTuple

from control import BINARY, drive
from playtest import check_parser, editions, temporary_profile
from session import require


class Target(NamedTuple):
    hidden: float
    loop: float
    x: float
    y: float
    z: float


def trace(log, name):
    rows = re.findall(rf"^MARK \d+ {name} (.*)$", log, re.MULTILINE)
    require(rows, f"Missing scene target {name}")
    return [Target(*map(float, row.split())) for row in rows]


def states(log):
    return re.findall(r"^SCENE \d+ (.*)$", log, re.MULTILINE)


def run(
    binary,
    edition,
    out,
    level,
    frames,
    *,
    thread=None,
    events=(),
    retail=False,
    lang="en",
):
    start = ["+set", "developer", "1", "+set", "test_scene_exits", "1"]
    if retail:
        start += ["+set", "com_retailData", "1"]
    if thread:
        start += ["+bind", "F8", "testthread", thread]
    start += ["+devmap", level + "$" + level + "_start1"]
    with (
        temporary_profile(out.parent) as profile,
        drive(
            edition,
            profile,
            out,
            binary=binary,
            start=start,
            language=lang,
            draw_every=120,
        ) as game,
    ):
        if level == "garden2":
            # The opening scene also changes the volume and Cat availability.
            game.step(1200)
            game.until(lambda s: s["cinematic"] == "0", 600)
            game.step(2, "down F8")
            game.step(frames, "up F8")
        else:
            game.replay_events(events)
            game.step(frames - game.frame)
        require(int(game.state["health"]) > 0, f"Player died in {out}")
    return (out / "game.log").read_text(errors="replace")


def garden(binary, edition, out, retail):
    for thread in ("Collapse_Bridge1", "Collapse_Bridge2", "Collapse_Second_Bridge1"):
        log = run(
            binary, edition, out / thread, "garden2", 560, thread=thread, retail=retail
        )
        history = states(log)
        # The second bridge can trigger twice. Check each return of control.
        returns = [
            state
            for last, state in itertools.pairwise(history)
            if last.startswith("1 ") and state.startswith("0 ")
        ]
        normal = "0 0 1 1.000 Null"
        expected = "0 0 0 0.500 Null" if retail else normal
        require(
            len(returns) >= 2
            and returns[0] == normal
            and all(s == expected for s in returns[1:]),
            f"{thread} exits {returns}",
        )

    log = run(
        binary,
        edition,
        out / "ice",
        "garden3",
        550,  # The marble reaches the stationary player shortly afterwards.
        thread="Garden3_IceFloor_Break1",
        events=[(521, "down F8"), (523, "up F8")],
        retail=retail,
    )
    wall = trace(log, "t71")
    require(
        wall[0].z == -2864 and wall[-1].z == (-2864 if retail else -2366),
        f"Exit wall at {wall[-1]}",
    )


def fortress(binary, edition, out, retail, lang, skip):
    log = run(
        binary,
        edition,
        out / f"fortress-{lang}-{skip}",
        "fortress1",
        1336 if skip else 1820,
        events=[(996, "down Escape"), (998, "up Escape")] if skip else (),
        lang=lang,
        retail=retail,
    )
    if lang == "de":
        require("base_g.pk3" in log, "Missing German script")
    bridge = trace(log, "drawbridge")
    require(
        any(b.loop for b in bridge) and bridge[-1].x == 192, "Drawbridge did not lower"
    )
    require(
        bool(bridge[-1].loop) == (skip and retail),
        f"Drawbridge loop at exit {bridge[-1]}",
    )
    last = states(log)[-1]
    callback = "Fortress1_Skipthread" if retail and not skip else "Null"
    require(last == f"0 0 1 1.000 {callback}", f"Fortress exit {last}")


def funhouse(binary, edition, out, retail, skip):
    trial = out / ("skip" if skip else "watch")
    events = [(760, "down F8"), (762, "up F8")]
    if skip:
        events += [
            (770, "down Escape"),
            (772, "up Escape"),
            (831, f"capture {trial / 'floor.png'}"),
        ]
    log = run(
        binary,
        edition,
        trial,
        "funhouse",
        915 if skip else 1990,
        thread="Funhouse_Hatter_Cinema1",
        events=events,
        retail=retail,
    )
    require(
        log.count("EXIT commit source=funhouse target=hatter1$hatter1_start1") == 1,
        "Expected one Hatter transition",
    )
    scene = log.split("Server: hatter1")[0]
    alice = trace(scene, "fakeplayer")[-1]
    hatter = trace(scene, "hatter_actor1")[-1]
    missing = retail and skip
    require(bool(hatter.hidden) == missing, f"Hatter at exit {hatter}")
    require((alice.y < -2100 and alice.z < -200) != missing, f"Alice at exit {alice}")
    if not skip:
        last = states(scene)[-1]
        require(
            last.endswith("Skipthread_H1" if retail else "Null"),
            f"Floor callback {last}",
        )


if __name__ == "__main__":
    args = check_parser(__doc__, "scene-exits", BINARY).parse_args()
    for edition, media, dest in editions(args):
        for retail in (True, False):
            out = dest / ("retail" if retail else "fixed")
            out.mkdir(exist_ok=True)
            garden(args.binary, edition, out, retail)
            for skip in (True, False):
                fortress(args.binary, edition, out, retail, "en", skip)
                if (media / "base/loc/base_g.pk3").exists():
                    fortress(args.binary, edition, out, retail, "de", skip)
                funhouse(args.binary, edition, out, retail, skip)
            print(
                f"PASS {edition} {out.name} Garden bridges, ice, Fortress and Funhouse"
            )
