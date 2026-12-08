"""Test live input separately from an assisted sweep of campaign exits."""

import argparse
import csv
import math
import re
import tempfile
from itertools import pairwise
from pathlib import Path
from zipfile import ZipFile

import campaign_pad
from campaign_ending import check_ending
from campaign_route import level, route
from chess_course import check_boards, path_nodes
from control import BINARY, drive, events
from playtest import MEDIA, ROOT, check, check_run, snapshots
from scenes import check_water
from session import SCRIPTS, archive_sample, require, save_files, save_header, vector
from session import drive as replay

MEDIUM = ("village-exit.txt", "pandemonium-exit.txt", "fortress1-exit.txt")
EASY = (
    *MEDIUM,
    "fortress2-exit.txt",
    "fortress1-return-exit.txt",
    "skool1-exit.txt",
    "skool2-exit.txt",
    "skool1-return-exit.txt",
    "potears1-exit.txt",
    "potears2-exit.txt",
    "potears3-exit.txt",
    "utemple-exit.txt",
    "garden1-exit.txt",
    "garden2-exit.txt",
    "garden3-exit.txt",
    "garden4-exit.txt",
    "centipede1-exit.txt",
    "centipede2-exit.txt",
    "wforest-exit.txt",
    "wchess1-exit.txt",
    "wchess2-exit.txt",
    "rchess1-exit.txt",
    "funhouse-exit.txt",
    "hatter1-exit.txt",
    "hatter2-exit.txt",
    "jlair1-exit.txt",
    "jlair2-exit.txt",
    "wforest-return-exit.txt",
    "hedge1-exit.txt",
    "tower1-exit.txt",
    "hedge2-exit.txt",
    "tower2-exit.txt",
    "hedge3-exit.txt",
    "tower3-exit.txt",
    "grounds1-exit.txt",
    "grounds2-exit.txt",
    "facade-exit.txt",
    "keep-exit.txt",
)
ENDING = "qlair-ending.txt"
# The two recordings have the same inputs through these frames.
SHARED = {"pandemonium-exit.txt": 1243, "fortress1-exit.txt": 314}
STATE = ("skill", "health", "mana", "held", "inventory")
INTERVAL = 70  # 50 ms ticks, including the fade, reconnect and automatic save


def probe_script(rows, media, path):
    """Dispatch the BSP entity's effect or the script's map event, never +map per hop."""
    lines = []
    with ZipFile(media / "base/pak0.pk3") as pak:
        for i, row in enumerate(rows[1:], 1):
            site, target = row["exit"], row["destination"]
            if re.fullmatch(r"\*\d+", site):
                cmd = f"test_exit {site}"
            else:
                require(re.fullmatch(r"\w+(?:\$\w+)?", target), f"Bad target {target}")
                script = pak.read(site).decode("latin1")
                script = re.sub(r"/\*.*?\*/|//[^\r\n]*", "", script, flags=re.DOTALL)
                call = r'\bmap\s*\(\s*"' + re.escape(target) + r'"\s*\)'
                require(
                    re.search(call, script, re.IGNORECASE),
                    f"{site} missing exit to {target}",
                )
                cmd = f"script map {target}"
            lines.append(f"{i * INTERVAL} cmd {cmd}")
    frames = len(rows) * INTERVAL
    lines.append(f"{frames} sample end")
    path.write_text("\n".join(lines) + "\n")
    return frames


def check_handoff(target, section, previous, first):
    # Some level scripts refill both stats before publishing the first
    # snapshot. Require the corresponding Player::FullStats event.
    expected = {key: previous[key] for key in STATE}
    startup = section.partition(f"NATIVE frame={first['frame']} ")[0]
    refills = re.findall(
        r"^FULL_STATS time=\d+ health=(\d+) mana=(\d+)$", startup, re.MULTILINE
    )
    refill = level(target) in {
        "potears3",
        "utemple",
        "garden1",
        "wforest",
        "funhouse",
        "hatter1",
        "hatter2",
        "jlair1",
        "jlair2",
    }
    # The Queen’s setup and main threads each call full_stats at entry.
    count = 2 if level(target) == "qlair" else int(refill)
    require(
        refills == [("100", "100")] * count,
        f"{target}: unexpected full_stats events {refills}",
    )
    if count:
        expected.update(health="100", mana="100")
    if level(target) == "hedge2":
        # maps/hedge2.scr grants w_turtleshell.tik at waitForPlayer for
        # the underwater passage. The rest of the inventory carries over.
        expected["inventory"] += ",Turtle_Shell"
    for key, value in expected.items():
        require(
            first[key] == value,
            f"{target}: expected {key}={value}, got {first[key]}",
        )


# Only count distinct actors on the current map and before the actual exit.
ENCOUNTERS = {
    "potears2": {"c_armyant": 2},
    "potears3": {"c_duchess": 1},
    "rchess1": {"c_chess_red_king": 1},
    "funhouse": {"c_tweedle_dee": 1, "c_tweedle_dum": 1},
    "hatter2": {"c_madhatter": 1},
    "hedge1": {"cardguard_spade": 2},
    "tower1": {"c_boojum": 4},
    "hedge2": {"c_snark": 2},
    "tower2": {"c_snark": 4},
    "hedge3": {"c_boojum": 2, "c_clockwork": 2, "c_jabberspawn": 2},
    "grounds2": {"cardguard_diamond": 1, "cardguard_spade": 5},
    "facade": {
        "cardguard_club": 2,
        "cardguard_heart": 8,
        "cardguard_spade": 1,
        "c_boojum": 1,
    },
}


def air_refills(text):
    return [
        int(now)
        for now, until in re.findall(
            r"^AIR time=(\d+) until=(\d+)$", text, re.MULTILINE
        )
        if int(until) - int(now) == 20_000
    ]


def check_encounter(name, section):
    before_exit = section.partition("EXIT request ")[0]
    if name == "tower2":
        # Both demo routes skip the first two switches. The underwater
        # passage between switches two and three supplies a fresh breath.
        check_water(before_exit)
        pipes = before_exit.partition("thread=MoveWater2\n")[2].partition(
            "thread=MoveWater3\n"
        )[0]
        require(
            air_refills(pipes),
            "Missing air refill in the tower pipes",
        )
    if name == "hatter2":
        # Jumping round the center of the dial skips the boss in the
        # original recording. Require the encounter before the rescue.
        triggers = re.findall(
            r"^TRIGGER time=\d+ entity=\d+ model=(\*\d+) thread=(drawbridgeMove|hatter_cat|Hatter2_Gryphon_Cinema1)$",
            before_exit,
            re.MULTILINE,
        )
        require(
            triggers
            == [
                ("*39", "drawbridgeMove"),
                ("*3", "hatter_cat"),
                ("*51", "Hatter2_Gryphon_Cinema1"),
            ],
            f"Unexpected Hatter battle triggers: {triggers}",
        )
        battle = before_exit.partition("thread=hatter_cat\n")[2]
        before_exit = battle.partition("thread=Hatter2_Gryphon_Cinema1")[0]
    if name in {"wchess1", "hatter1", "hedge2"}:
        # Record successful lever scripts, not button presses near the lever.
        levers = re.findall(
            r"^USE_OBJECT time=\d+ entity=\d+ model=models/lever\.tik thread=(\w+)$",
            before_exit,
            re.MULTILINE,
        )
        if name == "wchess1":
            require(
                levers == ["cinema_ring_bell_thread", "cinema_raise_water_thread"],
                f"Unexpected castle levers: {levers}",
            )
        elif name == "hedge2":
            # Both recordings use the guards to jump onto the upper catwalk.
            # Take the long way through the water gate and back up the well.
            require(
                levers == ["OpenRobodoors", "OpenEnd"],
                f"Unexpected hedge maze levers: {levers}",
            )
        else:
            # Both original recordings can jump straight to the last lever.
            # Exercise the gear bridge, mirror room, prison and tea party.
            require(
                sorted(levers[:2]) == ["Gear_Bridge_One", "Gear_Bridge_Two"]
                and levers[2:] == ["Open_ClockRoom_Door", "Open_Port", "stop_clock"],
                f"Unexpected clock tower levers: {levers}",
            )
            puzzles = re.findall(
                r"^TRIGGER time=\d+ entity=\d+ model=(\*\d+) thread=(Hatter1_Cinema[12]|extendo|cube_[1-4])$",
                before_exit,
                re.MULTILINE,
            )
            require(
                puzzles[:3]
                == [
                    ("*95", "Hatter1_Cinema1"),
                    ("*78", "Hatter1_Cinema2"),
                    ("*20", "extendo"),
                ]
                and sorted(puzzles[3:])
                == [
                    ("*132", "cube_3"),
                    ("*133", "cube_4"),
                    ("*134", "cube_1"),
                    ("*34", "cube_2"),
                ],
                f"Unexpected clock tower triggers: {puzzles}",
            )
    if name == "funhouse":
        # The opening cinematic frees cell 2. The other seven clocks can
        # be hit in any order, but each must run its own cell's script.
        clocks = re.findall(
            r"^TRIGGER time=\d+ entity=\d+ model=(\*\d+) thread=(MirrorTrigger|Funhouse_Rotate_Tuber|cell[1-8])$",
            before_exit,
            re.MULTILINE,
        )
        require(
            clocks[:2] == [("*23", "MirrorTrigger"), ("*49", "Funhouse_Rotate_Tuber")]
            and sorted(clocks[2:])
            == [
                ("*180", "cell4"),
                ("*181", "cell3"),
                ("*182", "cell5"),
                ("*183", "cell6"),
                ("*184", "cell7"),
                ("*185", "cell8"),
                ("*21", "cell1"),
            ],
            f"Unexpected Funhouse triggers: {clocks}",
        )
    if name == "potears3":
        # The stand-in turns toward the Jackbomb before its first animation.
        # Uninitialized speed made this turn NaN and changed later random draws.
        turns = [
            tuple(map(float, row))
            for row in re.findall(
                r"^TURN time=\d+ speed=(\S+) yaw=(\S+) offset=(\S+)$",
                before_exit,
                re.MULTILINE,
            )
        ]
        require(
            turns
            and turns[0][0] == 1
            and 20 < turns[0][2] < 30
            and all(math.isfinite(value) for turn in turns for value in turn),
            f"Invalid scripted turn on the kitchen ledge: {turns[:2]}",
        )
    if name == "centipede2":
        # Each opening closes on a hit. The sixth starts a sequence of
        # animations, long before damage could exhaust the actor's health.
        hits = re.findall(
            r"^DAMAGE time=(\d+) entity=(\d+) model=models/c_centipede\.tik amount=[\d.]+ health=[\d.]+$",
            before_exit,
            re.MULTILINE,
        )
        require(
            len({time for time, _ in hits}) == 6
            and len({actor for _, actor in hits}) == 1,
            f"Expected six distinct Centipede hits, got {hits}",
        )
        death = re.findall(
            r"^EFFECT sound/character/centipede/death_(\w+)\.wav$",
            before_exit,
            re.MULTILINE,
        )
        require(
            death == ["start", "thrash", "end"],
            f"Unexpected Centipede death sequence: {death}",
        )
    if name in {"utemple", "hedge2"}:
        # ResetDrownTime can run several times in a tick, so count elapsed
        # play between refills instead of counting bubble contacts.
        if name == "hedge2":
            dive, _, escape = before_exit.partition("thread=OpenRobodoors\n")
            first = air_refills(dive)
            last = air_refills(escape.partition("thread=OpenEnd\n")[0])
        else:
            first = last = air_refills(before_exit)
        require(
            first and last and last[-1] - first[0] > 20_000,
            f"{name}: missing air refills across the underwater route",
        )
    for model, count in ENCOUNTERS.get(name, {}).items():
        hits = re.findall(
            rf"^DAMAGE time=\d+ entity=(\d+) model=models/{model}\.tik amount=[\d.]+ health=(-?[\d.]+)$",
            before_exit,
            re.MULTILINE,
        )
        defeated = {entity for entity, health in hits if float(health) <= 0}
        require(
            len(defeated) >= count,
            f"{name}: expected {count} defeated {model} actors, got {defeated}",
        )


def watch_time(before_exit):
    stops = re.findall(
        r"^DEAD_TIME time=(\d+) seconds=([\d.]+) events=(\d+) animations=(\d+)$",
        before_exit,
        re.MULTILINE,
    )
    require(len(stops) == 1, f"Expected one Deadtime Watch activation, got {stops}")
    start, duration, events, animations = stops[0]
    require(
        duration == "20.000"
        and int(events) > 0
        and int(animations) > 0
        and "EFFECT sound/item/watch/use_watch.wav\n" in before_exit,
        f"Missing Watch effects: {stops}",
    )
    return int(start)


def check_lair(section, active):
    """Check the Watch and the two stepping stones beyond the Caterpillar."""
    before_exit = section.partition("EXIT request ")[0]
    start = watch_time(before_exit)
    cat = re.search(
        r"^TRIGGER time=(\d+) entity=\d+ model=\*10 thread=JLair1_Caterpillar_Cinema1$",
        before_exit,
        re.MULTILINE,
    )
    require(
        cat and int(cat[1]) > start + 20_000,
        "Expected the Caterpillar scene after the Watch expires",
    )
    # Bounds of triggers *18 and *2. The retail demos use knockback to
    # bypass this part of the climb. Check player positions in order.
    path = (vector(s) for s in active if int(s["time"]) > int(cat[1]))
    for center, extent in [
        ((-2656, 3360, 2432), (96, 32, 128)),
        ((-2688, 3872, 2816), (64, 96, 64)),
    ]:
        require(
            any(
                all(
                    abs(p - c) <= r
                    for p, c, r in zip(point, center, extent, strict=True)
                )
                for point in path
            ),
            f"Missed lava ledge at {center}",
        )


def check_arena(section, active):
    # JLair2_Jabber_Fight releases the end trigger after three 30-second
    # waits. Damage here cannot deplete the Jabberwock's 99,999 health.
    play = next((int(s["time"]) for s in active if s["cinematic"] == "0"), None)
    triggers = re.findall(
        r"^TRIGGER time=(\d+) entity=\d+ model=(\*\d+) thread=(JLair2_Dead_Jabber|pickup_eye)$",
        section.partition("EXIT request ")[0],
        re.MULTILINE,
    )
    require(
        play is not None
        and [(model, name) for _, model, name in triggers]
        == [("*1", "JLair2_Dead_Jabber"), ("*2", "pickup_eye")]
        and play + 90_000 <= int(triggers[0][0]) < int(triggers[1][0]),
        f"Expected 90 seconds of survival and the Eye pickup, got {triggers}",
    )


def check_forest_return(section):
    # Check the real secret-door script and the wall's damage handler.
    # Simply reaching the map-change volume skips both interactions.
    events = re.findall(
        r"^(TRIGGER|WALL_BREAK) time=\d+ entity=\d+ model=(\*\d+) "
        r"thread=(Open_Humpty_Door|Alice_Destroy_Wall|wallkilled|Hedge_Maze_Entrance)"
        r"(?: eyebeam=(\d))?$",
        section.partition("EXIT request ")[0],
        re.MULTILINE,
    )
    require(
        events
        == [
            ("TRIGGER", "*30", "Open_Humpty_Door", ""),
            ("TRIGGER", "*11", "Alice_Destroy_Wall", ""),
            ("WALL_BREAK", "*36", "wallkilled", "1"),
            ("TRIGGER", "*37", "Hedge_Maze_Entrance", ""),
        ],
        f"Unexpected forest return sequence: {events}",
    )


def check_maze(section, active):
    # The child opens the doors briefly. Our route steps on the same
    # moving plate (*18) and stops time to hold them open for the walk.
    before_exit = section.partition("EXIT request ")[0]
    start = watch_time(before_exit)
    require(
        "EFFECT sound/weapon/blunderbuss/bb_explode.wav\n" in before_exit
        and "model=*37 thread=SeekStart\n" in before_exit,
        "Missing corner ambush or chase",
    )
    plate = next((s for s in active if int(s["time"]) == start), None)
    require(
        plate is not None
        and int(plate["ground"]) < 1022
        and all(
            abs(p - c) <= r
            for p, c, r in zip(
                vector(plate), (3136, 4096, 1940), (32, 32, 4), strict=True
            )
        ),
        "Expected the Watch to start on the maze pressure plate",
    )
    require(
        any(
            start < int(s["time"]) < start + 20_000 and vector(s)[0] < 2896
            for s in active
        ),
        "Did not pass the gate before time resumed",
    )


def check_first_tower(section):
    # The recorded demos skip the lower spiral. Require the three faces
    # along that vent run during the Watch, then the upper one after it.
    before_exit = section.partition("EXIT request ")[0]
    start = watch_time(before_exit)
    faces = {}
    for time, model, thread in re.findall(
        r"^TRIGGER time=(\d+) entity=\d+ model=(\*\d+) thread=(Face\d+Thread)$",
        before_exit,
        re.MULTILINE,
    ):
        faces.setdefault((model, thread), int(time))
    require(
        list(faces)
        == [
            ("*1", "Face1Thread"),
            ("*93", "Face2Thread"),
            ("*94", "Face3Thread"),
            ("*96", "Face4Thread"),
        ],
        f"Missing or out-of-order tower faces: {faces}",
    )
    first, second, third, fourth = faces.values()
    require(
        start < first < second < third < start + 20_000 < fourth,
        f"Unexpected Watch timing on the vents: {start}, {faces}",
    )


def check_last_maze(section, active):
    # The retail demos jump from the lower wheel to the last vent. Follow
    # the sky-camera triggers through the maze and both galleries instead.
    before_exit = section.partition("EXIT request ")[0]
    skies = {}
    for time, model, sky in re.findall(
        r"^TRIGGER time=(\d+) entity=\d+ model=\*(\d+) thread=change_to_sky(\d+)$",
        before_exit,
        re.MULTILINE,
    ):
        skies.setdefault((int(model), int(sky)), int(time))
    require(
        list(skies)
        == [
            (86, 1),
            (87, 2),
            (88, 2),
            (96, 6),
            (98, 6),
            (97, 5),
            (99, 5),
            (89, 2),
            (100, 2),
            (101, 3),
            (103, 3),
            (102, 2),
            (90, 2),
            (91, 3),
            (92, 3),
            (93, 4),
            (94, 4),
            (95, 6),
            (109, 6),
            (110, 7),
        ],
        f"Missing or out-of-order maze passages: {skies}",
    )
    start = watch_time(before_exit)
    require(
        skies[97, 5] < start < start + 20_000 < skies[99, 5],
        "Expected the Watch during the lower hedge ambush",
    )
    check_spike_gear(before_exit, active, skies[89, 2], skies[100, 2])


def check_spike_gear(section, active, begin, end):
    # SpikeGearsMesh rotates *11 through half a turn in 15 seconds. Pair
    # actual model samples with the player snapshot from the same tick.
    positions = {s["frame"]: s for s in active if begin < int(s["time"]) < end}
    crossing = []
    for frame, roll in re.findall(
        r"^MODEL frame=(\d+) entity=\d+ parent=1023 origin=4050\.000,-2048\.000,752\.000 "
        r"angles=0\.000,0\.000,(-?[\d.]+) anim=\d+ pose=\d+ name=\*11$",
        section,
        re.MULTILINE,
    ):
        if frame in positions:
            state = positions[frame]
            x, y, z = vector(state)
            if 3750 < x < 3848 and -2260 < y < -1840 and abs(z - 360) < 1:
                crossing.append((int(state["time"]), y, float(roll)))
    require(
        len(crossing) >= 3 and crossing[0][1] > -1920 and crossing[-1][1] < -2170,
        f"Missing spike gear crossing: {crossing}",
    )
    for (t0, y0, r0), (t1, y1, r1) in pairwise(crossing):
        dt = (t1 - t0) / 1000
        require(
            dt > 0
            and abs(y0 - y1 - 64 * dt) < 1
            and abs((r0 - r1) % 360 - 12 * dt) < 0.2,
            f"Expected a walk in step with the turning gear: {crossing}",
        )


def check_clock_tower(section, active):
    before_exit = section.partition("EXIT request ")[0]
    rooms = re.findall(
        r"^TRIGGER time=\d+ entity=\d+ model=\*(\d+) thread=Room(\d+)Tele$",
        before_exit,
        re.MULTILINE,
    )
    require(
        list(dict.fromkeys(rooms))
        == [("4", "1"), ("49", "2"), ("50", "2"), ("51", "3")],
        f"Missing or out-of-order tower checkpoints: {rooms}",
    )
    # These triggers select the destination for a fall. The route stays
    # on the machinery without taking a recovery teleport in any room.
    require(
        all(math.dist(vector(a), vector(b)) < 64 for a, b in pairwise(active)),
        "Unexpected displacement in the clock tower",
    )
    # Resolve the supporting entity in each marked snapshot, independent
    # of its server number. Check the crank, gears, pedals, cage and latch.
    support = {s["frame"]: s["ground"] for s in active}
    landed = [
        int(model)
        for frame, entity, model in re.findall(
            r"^MODEL frame=(\d+) entity=(\d+) .* name=\*(\d+)$",
            before_exit,
            re.MULTILINE,
        )
        if support.get(frame) == entity
    ]
    require(
        list(dict.fromkeys(landed))
        == [23, 24, 26, 27, 28, 45, 29, 30, 38, 21, 43, 13, 20, 44, 14, 12],
        f"Unexpected clock tower landing sequence: {landed}",
    )


def check_drawbridge(section, active):
    # The Jabberwock's kill thread starts a farewell scene. Drawbridge()
    # then rotates *20 down 90 degrees in ten seconds. Check the actual
    # brush pitch and which entity supports Alice before the gate scene.
    before_exit = section.partition("EXIT request ")[0]
    defeated = re.search(
        r"^DAMAGE time=(\d+) entity=\d+ model=models/c_jabberwock\.tik amount=[\d.]+ health=(?:-[\d.]+|0\.0+)$",
        before_exit,
        re.MULTILINE,
    )
    gate = re.search(
        r"^TRIGGER time=(\d+) entity=\d+ model=\*17 thread=GnomeGuard$",
        before_exit,
        re.MULTILINE,
    )
    require(
        defeated and gate, "Expected the Jabberwock's defeat and the Gnome at the gate"
    )
    states = {s["frame"]: s for s in active}
    pitches = []
    crossed = False
    for frame, entity, pitch in re.findall(
        r"^MODEL frame=(\d+) entity=(\d+) .* angles=([\d.]+),0\.000,0\.000 .* name=\*20$",
        before_exit,
        re.MULTILINE,
    ):
        state = states.get(frame)
        if not state or not int(defeated[1]) < int(state["time"]) < int(gate[1]):
            continue
        angle = float(pitch)
        if angle == 270 and state["ground"] == entity:
            crossed = True
        if not crossed and 270 < angle < 360:
            pitches.append((int(state["time"]), angle))
    require(
        crossed and len(pitches) >= 2,
        f"Expected a moving bridge and a supported crossing: {pitches}",
    )
    first, last = pitches[0], pitches[-1]
    elapsed = (last[0] - first[0]) / 1000
    require(
        elapsed >= 3 and abs(first[1] - last[1] - 9 * elapsed) < 0.1,
        f"Unexpected drawbridge motion: {pitches}",
    )


def check_causeway(section, active):
    before_exit = section.partition("EXIT request ")[0]
    waves = re.findall(
        r"^TRIGGER time=(\d+) entity=\d+ model=\*(\d+) thread=Spawner(\d+)$",
        before_exit,
        re.MULTILINE,
    )
    stop = watch_time(before_exit)
    require(
        [(model, name) for _, model, name in waves]
        == [("29", "02"), ("30", "04"), ("31", "06"), ("32", "08")]
        and int(waves[0][0])
        < stop
        < int(waves[1][0])
        < stop + 20_000
        <= int(waves[2][0]),
        f"Expected the Watch over the second causeway ambush: {waves}",
    )
    # The outer trail passes all three super essences. An audio effect
    # alone doesn't show that both vials were filled on the correct bank.
    require(
        before_exit.count("EFFECT sound/item/essence/super/mtespu.wav\n") == 3,
        "Expected three super essence pickups on the causeway",
    )
    for wave, point in zip(
        waves[1:],
        [(1704, 4752, -704), (3992, 3800, -704), (6096, 1176, -640)],
        strict=True,
    ):
        require(
            any(
                int(s["time"]) > int(wave[0])
                and s["health"] == s["mana"] == "100"
                and math.dist(vector(s), point) < 32
                for s in active
            ),
            f"Missing full vials at {point}",
        )


def check_facade_lift(section, active):
    # Facade_Lift orders a 1500-unit rise and a 1024-degree turn over ten
    # seconds. Only the opening part of the move is visible before the load.
    trigger = re.findall(
        r"^TRIGGER time=(\d+) entity=\d+ model=\*14 thread=Facade_Lift$",
        section,
        re.MULTILINE,
    )
    require(len(trigger) == 1, f"Expected one Facade lift activation, got {trigger}")
    states = {s["frame"]: s for s in active if int(s["time"]) >= int(trigger[0])}
    samples = []
    for frame, z, yaw in re.findall(
        r"^MODEL frame=(\d+) entity=\d+ parent=\d+ origin=320\.000,2976\.000,(-?[\d.]+) "
        r"angles=0\.000,([\d.]+),0\.000 .* name=\*15$",
        section,
        re.MULTILINE,
    ):
        if (state := states.get(frame)) and state["cinematic"] != "0":
            samples.append((int(state["time"]), float(z) + 1580, float(yaw)))
    require(
        len(samples) >= 4 and samples[0][1:] == (0, 0) and samples[-1][1] > 530,
        f"Missing the start or rise of the Facade lift: {samples}",
    )
    # Use height to unwrap the yaw when the first revolution completes.
    previous = None
    for now, rise, yaw in samples[1:]:
        angle_error = (yaw - rise * 1024 / 1500 + 180) % 360 - 180
        require(
            rise > 0 and abs(angle_error) < 0.1,
            f"Lift misaligned at {now}: {rise}, {yaw}",
        )
        if previous:
            elapsed = (now - previous[0]) / 1000
            require(
                elapsed > 0 and abs(rise - previous[1] - 150 * elapsed) < 0.01,
                f"Unexpected lift speed at {now}: {samples}",
            )
        previous = now, rise


def check_facade(section, active):
    # The recordings jump directly to the upper causeway. Require the route
    # through the lower cave and both steam shafts in the input playthrough.
    stop = watch_time(section.partition("EXIT request ")[0])
    require(
        any(
            int(s["time"]) < stop
            and s["health"] == s["mana"] == "100"
            and math.dist(vector(s), (-1720, -185, -2736)) < 32
            for s in active
        ),
        "Missing the large essence beyond the lava gap",
    )
    after = stop + 20_000
    for x, y, low, high in ((-1232, -2608, -2530, -2310), (-496, -2872, -2500, -1720)):
        rises = [
            (int(s["time"]), vector(s)[2])
            for s in active
            if int(s["time"]) > after
            and s["ground"] == "1023"
            and abs(vector(s)[0] - x) <= 80
            and abs(vector(s)[1] - y) <= 80
            and vector(s, "velocity")[2] > 0
        ]
        require(
            rises and rises[0][1] < low and rises[-1][1] > high,
            f"Missing the steam ascent at {x}, {y}",
        )
        after = rises[-1][0]
    check_facade_lift(section, active)


def check_keep(section, active):
    # Each room has a different correct painting. As in the retail recordings,
    # the first shot starts the delayed return, then the next registers the win
    # before the script disables the targets. Neither event alone is enough.
    events = []
    for kind, when, model, thread in re.findall(
        r"^(USE_OBJECT|TRIGGER) time=(\d+) entity=\d+ model=(\S+) thread=(\S+)$",
        section,
        re.MULTILINE,
    ):
        if thread.endswith("_Lose") and events and events[-1][2] == thread:
            continue  # More than one card can hit the first painting.
        events.append((kind, model, thread, int(when)))
    expected = [("TRIGGER", "*1", "Lever_Cat_Dialog")]
    for suit, door, wrong, right in (
        ("Club", "*18", ("*60", "Jabber"), ("*62", "Tweedle")),
        ("Diamond", "*20", ("*23", "Hatter"), ("*21", "Jabber")),
        ("Spade", "*19", ("*59", "Jabber"), ("*58", "Hatter")),
    ):
        expected.extend(
            [
                ("USE_OBJECT", "models/lever.tik", "Keep_Rotate_Mirror"),
                ("TRIGGER", door, f"Door_{suit}_Close"),
                ("TRIGGER", wrong[0], f"{wrong[1]}_{suit}_Lose"),
                ("TRIGGER", right[0], f"{right[1]}_{suit}_Win"),
            ]
        )
    expected.append(("TRIGGER", "*45", "Keep_Cheshire_Dead"))
    require(
        [e[:3] for e in events] == expected,
        f"Unexpected Keep lever, door or portrait sequence: {events}",
    )

    states = {s["frame"]: int(s["time"]) for s in active}
    mirror = [
        (states[frame], float(yaw))
        for frame, yaw in re.findall(
            r"^MODEL frame=(\d+) entity=\d+ parent=\d+ origin=512\.000,2456\.000,-16\.000 "
            r"angles=0\.000,([\d.]+),0\.000 .* name=\*42$",
            section,
            re.MULTILINE,
        )
        if frame in states
    ]
    require(
        any(t < events[1][3] and yaw == 315 for t, yaw in mirror),
        f"Missing the initial mirror position: {mirror}",
    )
    positions = [(int(s["time"]), vector(s)) for s in active]
    for index, angle in ((1, 60), (5, 0), (9, 300)):
        lever, door, wrong, win, following = (e[3] for e in events[index : index + 5])
        require(
            any(lever < t < door and abs(yaw - angle) < 0.01 for t, yaw in mirror),
            f"Mirror did not turn to {angle} degrees: {mirror}",
        )
        require(
            any(
                lever < t < door
                and abs(x - 512) < 80
                and abs(y + 384) < 80
                and z >= 512 > prev[2]
                for (_, prev), (t, (x, y, z)) in pairwise(positions)
            ),
            f"Did not ride the steam to {events[index + 1][2]}",
        )
        require(
            door < wrong <= win < following
            and any(
                win <= t < following
                and math.dist(prev, pos) > 2000
                and math.dist(pos, (512, 3528, 273)) < 1
                for (_, prev), (t, pos) in pairwise(positions)
            ),
            f"Missing the return after {events[index + 3][2]}",
        )


def validate(text, rows, assisted, media=None):
    """Check the ordered handoffs and first active snapshot of each visit."""
    sections = re.split(r"^Server: ", text, flags=re.MULTILINE)
    require(len(sections) == len(rows) + 1, "Unexpected number of server starts")
    if not assisted:
        require(
            "playing opening.roq" in sections[0]
            and "PROBE " not in text
            and not re.search(r"^INPUT frame=\d+ cmd ", text, re.MULTILINE)
            and "Loading game..." not in text,
            "Expected uninterrupted New Game input",
        )
    results = []
    previous = None
    for i, (row, section) in enumerate(zip(rows, sections[1:], strict=True)):
        target = row["destination"]
        require(
            section.splitlines()[0] == target, f"Wrong server destination for {target}"
        )
        active = [
            s
            for s in snapshots(section)
            if (s["client"], s["server"], s["valid"]) == ("8", "2", "1")
        ]
        require(
            len(active) > 1
            and all(
                s["map"] == f"maps/{target}.bsp"
                and int(s["health"]) > 0
                and int(s["entities"]) > 1
                and (assisted or s["skill"] == active[0]["skill"])
                for s in active
            ),
            f"Missing live player on {target}",
        )
        first, last = active[0], active[-1]
        require(
            math.dist(vector(first), vector(row)) <= 0.01
            and int(last["time"]) > int(first["time"]),
            f"{target}: expected advancing play from {row['origin']}, got {first['origin']}",
        )
        if not assisted and previous:
            check_handoff(target, section, previous, first)
        previous = last

        # Constrain the event source as well as the requested map and spawn.
        markers = re.findall(
            r"^(?:EXIT |PROBE |CHANGELEVEL |SCRIPT map ).*$", section, re.MULTILINE
        )
        want = []
        if i + 1 < len(rows):
            next_row = rows[i + 1]
            site = next_row["exit"]
            pair = f"source={level(target)} target={next_row['destination']}"
            if site.startswith("*"):
                if assisted:
                    want.append(f"PROBE effect source={level(target)} model={site}")
                want.append(f"CHANGELEVEL source={level(target)} model={site}")
            else:
                want.append(f"SCRIPT map {pair}")
            want.append(f"EXIT request {pair}")
            if not assisted and level(target) == "facade":
                # The ascending platform reaches *18 just before the cutscene's
                # four-second wait expires. Both paths name the same entrance.
                want.append(f"SCRIPT map {pair}")
            want.append(f"EXIT commit {pair}")
            if not assisted:
                check_encounter(level(target), section)
                if level(target) == "wchess1":
                    check_boards(section, active, path_nodes(media))
                if level(target) == "jlair1":
                    check_lair(section, active)
                if level(target) == "jlair2":
                    check_arena(section, active)
                if target == "wforest$wforest_start2":
                    check_forest_return(section)
                if level(target) == "hedge1":
                    check_maze(section, active)
                if level(target) == "tower1":
                    check_first_tower(section)
                if level(target) == "hedge3":
                    check_last_maze(section, active)
                if level(target) == "tower3":
                    check_clock_tower(section, active)
                if level(target) == "grounds1":
                    check_drawbridge(section, active)
                if level(target) == "grounds2":
                    check_causeway(section, active)
                if level(target) == "facade":
                    check_facade(section, active)
                if level(target) == "keep":
                    check_keep(section, active)
                pickups = {
                    "wforest$wforest_start1": ("Eyestaff_staff",),
                    "wchess1$wchess1_start1": ("mallet",),
                    "rchess1$rchess1_start1": ("demondice",),
                    "funhouse$funhouse_start1": ("jacks",),
                    "hatter2": ("Eyestaff_blade", "watch"),
                    "jlair2$jlair2_start1": ("eyestaff",),
                    "wforest$wforest_start2": ("blunderbuss",),
                }.get(target, ())
                for pickup in pickups:
                    require(
                        pickup not in first["inventory"].split(",")
                        and pickup in last["inventory"].split(","),
                        f"Missing pickup of {pickup} on {target}",
                    )
                require(
                    re.search(
                        r"^CONTROL time=\d+ move=(?!0,0,0 )", section, re.MULTILINE
                    ),
                    f"No accepted movement on {target}",
                )
        require(
            [re.sub(r" time=\d+$", "", line) for line in markers] == want,
            f"{target}: expected {want}, observed {markers}",
        )
        slots = re.findall(r"^ARCHIVE write slot=(\S+)", section, re.MULTILINE)
        finale = not assisted and level(target) == "qlair"
        require(
            len(slots) == int(i > 0 or not assisted) + int(finale),
            f"{target}: unexpected saves {slots}",
        )
        if finale:
            check_ending(section, active, slots[1], media)
        results.append(
            {
                "visit": i + 1,
                "destination": target,
                "easy": row["easy"],
                "nightmare": row["nightmare"],
                "frame": first["frame"],
                "origin": first["origin"],
                **{key: first[key] for key in STATE},
                "slot": slots[0] if slots else "",
                "checkpoint": slots[1] if finale else "",
            }
        )
    names = [slot for _, slot in saves(results)]
    require(len(set(names)) == len(names), "Reused automatic save slot")
    return results


def saves(results):
    for r in results:
        for slot in (r["slot"], r["checkpoint"]):
            if slot:
                yield r, slot


def check_slots(profile, results):
    for r, slot in saves(results):
        save_files(profile, slot)
        time, name, comment = save_header(profile, slot)
        require(name == level(r["destination"]) and time > 0, f"Wrong save {slot}")
        # The opening village checkpoint precedes any cross-level state.
        if r["visit"] == 1:
            require(
                not (profile / "base/save" / f"{slot}.spv").exists(),
                "The first village save should have no cross-level state",
            )
            continue
        if slot == r["slot"]:
            require(
                comment.startswith(b"Starting "), f"Unexpected automatic save {slot}"
            )
        require(
            (profile / "base/save" / f"{slot}.spv").stat().st_size > 0,
            f"Missing persistent state for {slot}",
        )


def reopen(binary, media, profile, out, text, results):
    """Open every automatic save in a fresh process without current.spv."""
    folder = profile / "base/save"
    current = folder / "current.spv"
    writes = "\n".join(
        line for line in text.splitlines() if line.startswith("ARCHIVE write ")
    )
    for r, slot in saves(results):
        expected = archive_sample(writes, "write", slot)
        persistent = (folder / f"{slot}.spv").read_bytes() if r["visit"] > 1 else None
        current.unlink(missing_ok=True)
        after, log = replay(
            binary,
            media,
            profile,
            out / "restore",
            slot,
            80,
            ["+loadgame", slot],
            level(r["destination"]),
            script=False,
            audio=True,
        )
        require(
            f"Loading game...{slot}" in log
            and expected == archive_sample(log, "read", slot)
            and (current.read_bytes() if current.exists() else None) == persistent
            and int(after[80]["time"]) > int(expected["time"]),
            f"Restore mismatch for {slot}",
        )


def recording(name, difficulty):
    if difficulty == "medium":
        return list(events(SCRIPTS / name))
    if name == "village-exit.txt":
        sequence = list(events(SCRIPTS / name))
        # Click the row above medium in the retail difficulty menu.
        sequence[sequence.index((390, "move 160 131"))] = (390, "move 160 69")
        return sequence
    tail = list(events(SCRIPTS / "easy" / name))
    if name not in SHARED:
        return tail
    last = SHARED[name]
    head = [(n, op) for n, op in events(SCRIPTS / name) if n <= last]
    require(head[-1][0] == last < tail[0][0], f"Changed common input for {name}")
    return head + tail


def play(edition, profile, out, binary, rows, difficulty, legs, *, controller=False):
    scripts = [(name, recording(name, difficulty)) for name in legs]
    if controller:
        campaign_pad.check_inputs(action for _, script in scripts for action in script)
    ending = (
        recording(ENDING, difficulty)
        if level(rows[-1]["destination"]) == "qlair"
        else []
    )
    ticks = sum(script[-1][0] for _, script in scripts)
    if ending:
        ticks += ending[-1][0]
    # The Hatter's garden2 entrance runs for over a minute. Its retail
    # script deliberately leaves the Escape handler disabled.
    arrival_budget = 1800 if level(rows[-1]["destination"]) == "garden2" else 500
    with drive(
        edition,
        profile,
        out,
        binary=binary,
        limit=ticks + arrival_budget + 10,
        default_input=controller,
    ) as game:
        for (name, script), arrival in zip(scripts, rows[1:], strict=True):
            game.replay_events(script)
            target = arrival["destination"]
            require(
                game.state["map"] == f"maps/{target}.bsp"
                and game.state["skill"] == ("0" if difficulty == "easy" else "1"),
                f"Missed {target} after {name}: {game.state}",
            )
        if ending:
            game.replay_events(ending)
        else:
            # Escape during live play opens a menu. Skip only an arrival scene.
            if game.state["cinematic"] != "0":
                game.step(2, "pad start 1" if controller else "down Escape")
                game.step(1, "pad start 0" if controller else "up Escape")
            game.until(
                lambda s: s["cinematic"] == "0" and int(s["health"]) > 0, arrival_budget
            )
            require(game.step(1, "sample control")["menu"] == "0", "Menu still open")
    text = (out / "game.log").read_text()
    if ending:
        check_run(text, game.frame)
    else:
        check(text, rows[-1]["destination"], game.frame)
    # Re-read the emitted script with the restricted grammar too.
    journal = list(events(out / "input.txt"))
    require(journal, "Empty input journal")
    if controller:
        campaign_pad.check_inputs(journal)
        campaign_pad.check_play(text)
    return text


def run(args, edition, mode, difficulty=None):
    rows = route()
    out = args.out.resolve() / edition / mode
    if difficulty == "easy":
        out = out / "easy"
    if args.controller:
        out = out / "controller"
    out.mkdir(parents=True, exist_ok=True)
    table = out / "visits.tsv"
    table.unlink(missing_ok=True)
    media = ROOT / ".local/refs" / MEDIA[edition]
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        profile = Path(tmp)
        if mode == "input":
            legs = EASY if difficulty == "easy" else MEDIUM
            if args.controller:
                legs = campaign_pad.LEGS
            rows = rows[: len(legs) + 1]
            text = play(
                edition,
                profile,
                out,
                args.binary,
                rows,
                difficulty,
                legs,
                controller=args.controller,
            )
        else:
            script = out / "probe.txt"
            frames = probe_script(rows, media, script)
            _, text = replay(
                args.binary,
                media,
                profile,
                out,
                "probe",
                frames,
                ["+map", rows[0]["destination"]],
                rows[-1]["destination"],
                script=script,
                audio=True,
            )
        results = validate(text, rows, mode == "probe", media)
        check_slots(profile, results)
        if args.restore:
            reopen(args.binary, media, profile, out, text, results)
        with table.open("w", newline="") as f:
            writer = csv.DictWriter(
                f, fieldnames=results[0], delimiter="\t", lineterminator="\n"
            )
            writer.writeheader()
            writer.writerows(results)
    finish = (
        "ending, credits and main menu"
        if results[-1]["checkpoint"]
        else results[-1]["destination"]
    )
    slots = len(list(saves(results)))
    description = "controller medium" if args.controller else difficulty or mode
    print(
        f"PASS {edition} {description}: {len(results) - 1} exits to {finish}, "
        f"{slots} save slots" + (f", {slots} fresh restores" if args.restore else ""),
        flush=True,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--edition", choices=MEDIA)
    p.add_argument("--out", type=Path, default=ROOT / "build/campaign")
    p.add_argument("--mode", choices=("input", "probe"))
    p.add_argument(
        "--controller",
        action="store_true",
        help="Play the medium route using only a virtual SDL gamepad",
    )
    p.add_argument(
        "--difficulty", choices=("easy", "medium"), help="Select an input-only route"
    )
    p.add_argument(
        "--restore",
        action="store_true",
        help="Reopen each automatic save in a fresh process",
    )
    args = p.parse_args()
    if args.controller:
        if args.mode == "probe" or args.difficulty == "easy":
            p.error("--controller plays the medium input route")
        args.difficulty = "medium"
    if args.mode == "probe" and args.difficulty:
        p.error(
            "--difficulty selects an input route and cannot be used with --mode probe"
        )
    for edition in [args.edition] if args.edition else MEDIA:
        if args.mode != "probe":
            for difficulty in (
                [args.difficulty] if args.difficulty else ("medium", "easy")
            ):
                run(args, edition, "input", difficulty)
        if args.mode != "input" and not args.difficulty:
            run(args, edition, "probe")


if __name__ == "__main__":
    main()
