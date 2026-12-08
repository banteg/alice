"""Media-free controls and evidence checks for ALICE_AUTOMATION."""

import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import campaign_pad
from campaign import (
    EASY,
    ENDING,
    MEDIUM,
    check_arena,
    check_causeway,
    check_clock_tower,
    check_drawbridge,
    check_encounter,
    check_facade_lift,
    check_first_tower,
    check_forest_return,
    check_handoff,
    check_keep,
    check_lair,
    check_maze,
    check_spike_gear,
    recording,
    validate,
)
from campaign_ending import check_credits, check_essences, check_queens
from campaign_route import route
from chess_course import COURSES, check_boards
from control import Game, check_action, events
from scenes import check_water

BINARY = Path(sys.argv.pop(1)).resolve()


class AutomationTests(unittest.TestCase):
    def test_model_sample_is_per_frame(self):
        output = io.StringIO(
            "MODEL frame=1 entity=0 parent=1023 origin=1,2,3 angles=0,90,180 anim=5 pose=2 name=test model.tik\n"
            "MODEL frame=1 entity=2 parent=0 origin=0,0,0 angles=0,0,0 anim=0 pose=0 world=4,5,6 name=hat.tik\n"
            "NATIVE frame=1 time=50\nNATIVE frame=2 time=100\n"
        )
        process = SimpleNamespace(stdout=output, stdin=io.StringIO())
        with tempfile.TemporaryFile(mode="w+") as log:
            game = Game(process, log, io.StringIO(), 2)
            game.step(1, "sample models")
            self.assertEqual(game.models[0]["name"], "test model.tik")
            self.assertEqual(game.models[0]["origin"], "1,2,3")
            self.assertEqual(game.models[0]["angles"], "0,90,180")
            self.assertNotIn("world", game.models[0])
            self.assertEqual(game.models[2]["origin"], "0,0,0")
            self.assertEqual(game.models[2]["world"], "4,5,6")
            game.step()
            self.assertFalse(game.models)

    def test_live_routes(self):
        for skill, legs in (("easy", (*EASY, ENDING)), ("medium", MEDIUM)):
            for name in legs:
                with self.subTest(difficulty=skill, leg=name):
                    keys = set()
                    last = 0
                    for n, action in recording(name, skill):
                        self.assertGreaterEqual(n, max(1, last))
                        last = n
                        check_action(action)
                        kind, arg = action.split(" ", 1)
                        if kind in ("down", "press"):
                            self.assertNotIn(arg, keys)
                            keys.add(arg)
                        if kind in ("up", "release"):
                            self.assertIn(arg, keys)
                            keys.remove(arg)
                    self.assertGreater(last, 0)
                    self.assertFalse(keys)

    def test_controller_route(self):
        actions = [
            event for name in campaign_pad.LEGS for event in recording(name, "medium")
        ]
        campaign_pad.check_inputs(actions)
        for command in (
            "down W",
            "move 1 0",
            "cmd map keep",
            "pad a 1",
            "pad start 3",
            "pad attach",
            "pad rightx 32768",
            "pad righttrigger 0",
            "pad lefty -1",
        ):
            with self.subTest(command=command), self.assertRaises(ValueError):
                campaign_pad.check_inputs([*actions, (1, command)])

    def test_driver_guard(self):
        help_text = subprocess.check_output([BINARY, "--help"], text=True)
        self.assertIn("--drive", help_text)
        self.assertIn("--draw-every", help_text)
        result = subprocess.run(
            [BINARY, "--draw-every", "5"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--draw-every needs --drive", result.stderr)
        for args in (
            [],
            [
                "--hidden",
                "--profile",
                ".",
                "--step",
                "50",
                "--frames",
                "5",
                "--script",
                "events.txt",
            ],
        ):
            result = subprocess.run(
                [BINARY, "--drive", *args],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("--drive needs", result.stderr)

    def test_timing_and_input_journal(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = io.StringIO(
                "".join(f"NATIVE frame={i} time={i * 50}\n" for i in range(1, 7))
            )
            process = SimpleNamespace(stdout=output, stdin=io.StringIO())
            journal = io.StringIO()
            script = Path(tmp) / "route.txt"
            script.write_text(
                "# start at the next tick\n1 down W\n1 move 7 0\n3 up W\n"
            )
            with (Path(tmp) / "log").open("w") as log:
                game = Game(process, log, journal, 6)
                game.until(lambda s: s["time"] == "100", 2)
                game.replay(script)
                self.assertEqual(game.frame, 5)
                self.assertEqual(journal.getvalue(), "3 down W\n3 move 7 0\n5 up W\n")
                self.assertEqual(
                    process.stdin.getvalue(),
                    "step 1\nstep 1\ndown W\nmove 7 0\nstep 1\nstep 1\nup W\nstep 1\n",
                )
                with self.assertRaises(TimeoutError):
                    game.until(lambda _: False, 1)
                with self.assertRaises(ValueError):
                    game.step()
                game.reader.join()
            script.write_text("10 up W\n8 down W\n")
            with self.assertRaises(ValueError):
                list(events(script))

    def test_forbidden_actions(self):
        for action in ("cmd map gvillage", "step 5", "down W\ncmd god", "stop", "up "):
            with self.subTest(action=action), self.assertRaises(ValueError):
                check_action(action)

    def test_scripted_refill(self):
        before = {
            "health": "20",
            "mana": "12",
            "held": "Knife",
            "inventory": "Knife,cards",
            "skill": "0",
        }
        after = dict(before, frame="9", health="100", mana="100")
        event = "FULL_STATS time=400 health=100 mana=100\n"
        start = "NATIVE frame=9 client=8\n"
        check_handoff("potears3", event + start, before, after)
        setup = "FULL_STATS time=0 health=100 mana=100\n"
        check_handoff("qlair", setup + event + start, before, after)
        for log in (setup + start, event + start, setup + start + event):
            with self.assertRaises(ValueError):
                check_handoff("qlair", log, before, after)
        for log in (start, start + event, event * 2 + start):
            with self.assertRaises(ValueError):
                check_handoff("potears3", log, before, after)
        for change in ({"mana": "12"}, {"health": "20"}, {"inventory": "Knife"}):
            with self.assertRaises(ValueError):
                check_handoff("potears3", event + start, before, after | change)
        with self.assertRaises(ValueError):
            check_handoff("potears2", event + start, before, after)

    def test_second_maze_grants_only_the_shell(self):
        before = {
            "health": "76",
            "mana": "6",
            "inventory": "Knife,jacks",
            "held": "jacks",
            "skill": "0",
        }
        after = dict(before, frame="10", inventory="Knife,jacks,Turtle_Shell")
        check_handoff("hedge2$hedge2_start1", "", before, after)
        for inventory in (
            "Knife,jacks",
            "Knife,Turtle_Shell",
            "Knife,jacks,Turtle_Shell,watch",
        ):
            with self.assertRaises(ValueError):
                check_handoff("hedge2", "", before, dict(after, inventory=inventory))

    def test_chess_requires_both_complete_paths(self):
        nodes = {}
        events = []
        states = []
        for piece, path in COURSES.items():
            nodes[piece] = {index: (index * 128, 0, -128) for index in path}
            events.append(f"CHESS time={len(states)} active=1")
            for index in path:
                for step in (0, 14):
                    states.append(
                        {
                            "time": str(len(states)),
                            "origin": f"{128 * index + step},0,-128",
                        }
                    )
            events.append(f"CHESS time={len(states) - 1} active=0")
        log = "\n".join(events)
        check_boards(log, states, nodes)
        for bad in (
            events[1:],
            events[:2],
            [*events[:3], "EXIT request ignored", events[3]],
        ):
            with self.assertRaises(ValueError):
                check_boards("\n".join(bad), states, nodes)
        # Bypassing a board or jumping over a single intermediate square fails.
        for short in (states[2:], states[:-2], states[:6] + states[8:]):
            with self.assertRaises(ValueError):
                check_boards(log, short, nodes)

    def test_encounter_requires_distinct_defeated_actors_before_exit(self):
        hit = "DAMAGE time=500 entity=1 model=models/c_armyant.tik amount=8.750 health=0.000\n"
        other = hit.replace("entity=1", "entity=2")
        check_encounter("potears2", hit + other)
        for second in (
            hit,
            other.replace("health=0", "health=1"),
            other.replace("c_armyant", "c_duchess"),
            "EXIT request source=potears2\n" + other,
        ):
            with self.assertRaises(ValueError):
                check_encounter("potears2", hit + second)

    def test_funhouse_requires_clock_scripts_and_both_twins(self):
        def trigger(model, name):
            return f"TRIGGER time=100 entity=19 model=*{model} thread={name}\n"

        entrance = trigger(23, "MirrorTrigger") + trigger(49, "Funhouse_Rotate_Tuber")
        cells = [
            trigger(model, f"cell{cell}")
            for model, cell in [
                (21, 1),
                (181, 3),
                (180, 4),
                (182, 5),
                (183, 6),
                (184, 7),
                (185, 8),
            ]
        ]
        dee = "DAMAGE time=200 entity=8 model=models/c_tweedle_dee.tik amount=30.000 health=-1.000\n"
        dum = dee.replace("dee", "dum").replace("entity=8", "entity=9")
        clocks = "".join(cells)
        check_encounter("funhouse", entrance + clocks + dee + dum)
        check_encounter("funhouse", entrance + "".join(reversed(cells)) + dum + dee)
        for bad in (
            clocks + dum + dee,
            entrance + clocks.replace("cell5", "cell2") + dum + dee,
            entrance + clocks + cells[0] + dum + dee,
            entrance + clocks + dee + dee,
            entrance + clocks + dum + "EXIT request source=funhouse\n" + dee,
        ):
            with self.assertRaises(ValueError):
                check_encounter("funhouse", bad)

    def test_deadtime_watch_and_lava_climb(self):
        effects = (
            "EFFECT sound/item/watch/use_watch.wav\n"
            "DEAD_TIME time=1000 seconds=20.000 events=19 animations=5\n"
            "TRIGGER time=21200 entity=13 model=*10 thread=JLair1_Caterpillar_Cinema1\n"
        )
        steps = [
            {"time": "26000", "origin": "-2656,3360,2456"},
            {"time": "30900", "origin": "-2688,3872,2816"},
        ]
        check_lair(effects, steps)
        for bad in (
            effects.replace("events=19", "events=0"),
            effects.replace("animations=5", "animations=0"),
            effects.replace("seconds=20", "seconds=10"),
            effects.replace("21200", "20800"),
            effects.replace("TRIGGER", "EXIT request source=jlair1\nTRIGGER"),
        ):
            with self.assertRaises(ValueError):
                check_lair(bad, steps)
        with self.assertRaises(ValueError):
            check_lair(effects, steps[::-1])

    def test_jabberwock_survival_and_eye(self):
        rescue = "TRIGGER time=93600 entity=11 model=*1 thread=JLair2_Dead_Jabber\n"
        eye = "TRIGGER time=97450 entity=14 model=*2 thread=pickup_eye\n"
        states = [
            {"time": "450", "cinematic": "1"},
            {"time": "3550", "cinematic": "0"},
        ]
        check_arena(rescue + eye, states)
        for bad in (
            rescue,
            eye,
            eye + rescue,
            rescue + eye + eye,
            rescue.replace("93600", "93000") + eye,
            rescue + eye.replace("97450", "92500"),
            rescue + "EXIT request source=jlair2\n" + eye,
        ):
            with self.assertRaises(ValueError):
                check_arena(bad, states)

    def test_forest_return_requires_secret_and_eyestaff(self):
        secret = "TRIGGER time=5000 entity=88 model=*30 thread=Open_Humpty_Door\n"
        scene = "TRIGGER time=6000 entity=49 model=*11 thread=Alice_Destroy_Wall\n"
        wall = "WALL_BREAK time=20000 entity=97 model=*36 thread=wallkilled eyebeam=1\n"
        gate = "TRIGGER time=24000 entity=98 model=*37 thread=Hedge_Maze_Entrance\n"
        check_forest_return(secret + scene + wall + gate)
        for bad in (
            scene + wall + gate,
            secret + scene + gate,
            secret + scene + gate + wall,
            secret + scene + wall.replace("eyebeam=1", "eyebeam=0") + gate,
        ):
            with self.assertRaises(ValueError):
                check_forest_return(bad)

    def test_watch_must_hold_the_pressure_plate(self):
        section = (
            "EFFECT sound/weapon/blunderbuss/bb_explode.wav\n"
            "TRIGGER time=1500 entity=103 model=*37 thread=SeekStart\n"
            "EFFECT sound/item/watch/use_watch.wav\n"
            "DEAD_TIME time=2000 seconds=20.000 events=182 animations=143\n"
        )
        plate = {"origin": "3114,4118,1938", "time": "2000", "ground": "48"}
        through = {"origin": "2609,4309,1920", "time": "5100"}
        check_maze(section, [plate, through])
        for bad in (
            [plate | {"ground": "1022"}, through],
            [plate | {"origin": "3201,4096,1940"}, through],
            [plate, through | {"time": "22000"}],
        ):
            with self.assertRaises(ValueError):
                check_maze(section, bad)

    def test_first_tower_requires_both_vent_runs(self):
        watch = (
            "EFFECT sound/item/watch/use_watch.wav\n"
            "DEAD_TIME time=24900 seconds=20.000 events=32 animations=64\n"
        )
        faces = [
            f"TRIGGER time={time} entity=1 model=*{model} thread=Face{i}Thread\n"
            for i, (time, model) in enumerate(
                [(29650, 1), (31400, 93), (32750, 94), (86250, 96)], 1
            )
        ]
        valid = watch + "".join(faces)
        check_first_tower(valid + faces[3])
        for bad in (
            watch + faces[3],
            valid.replace("32750", "45000"),
            valid.replace("86250", "44000"),
            valid.replace(faces[3], "EXIT request " + faces[3]),
        ):
            with self.assertRaises(ValueError):
                check_first_tower(bad)

    def test_walking_between_the_moving_spikes(self):
        # A roll can wrap at zero while Alice walks south at 64 units/s.
        active = [
            {"frame": str(n), "time": str(1000 + n * 2250), "origin": f"3806,{y},360"}
            for n, y in enumerate((-1889, -2033, -2177))
        ]
        models = [
            f"MODEL frame={n} entity=89 parent=1023 origin=4050.000,-2048.000,752.000 "
            f"angles=0.000,0.000,{roll}.000 anim=0 pose=0 name=*11\n"
            for n, roll in enumerate((32, 5, 338))
        ]
        valid = "".join(models)
        check_spike_gear(valid, active, 500, 6000)
        for bad, states in (
            (valid.replace("name=*11", "name=*10"), active),
            (valid.replace("338.000", "5.000"), active),
            (valid.replace(models[1], ""), active),
            (valid, [active[0], active[1] | {"origin": "3806,-1950,360"}, active[2]]),
            (valid, [active[0], active[1], active[2] | {"time": "6000"}]),
        ):
            with self.assertRaises(ValueError):
                check_spike_gear(bad, states, 500, 6000)

    def test_clock_tower_requires_support_without_falling(self):
        rooms = [
            f"TRIGGER time={time} entity=8 model=*{model} thread=Room{room}Tele\n"
            for time, (model, room) in enumerate([(4, 1), (49, 2), (50, 2), (51, 3)])
        ]
        models = (23, 24, 26, 27, 28, 45, 29, 30, 38, 21, 43, 13, 20, 44, 14, 12)
        active = [
            {"frame": str(n), "ground": str(n + 10), "origin": f"8,16,{n * 10}"}
            for n in range(len(models))
        ]
        landings = [
            f"MODEL frame={n} entity={n + 10} parent=1023 name=*{model}\n"
            for n, model in enumerate(models)
        ]
        valid = "".join(rooms + landings)
        check_clock_tower(valid, active)
        for bad, states in (
            (valid.replace(rooms[1], ""), active),
            (valid.replace("entity=10 ", "entity=11 "), active),
            (
                valid.replace(landings[0], "").replace(
                    landings[1], landings[1] + landings[0]
                ),
                active,
            ),
            (valid.replace(landings[-1], "EXIT request exit\n" + landings[-1]), active),
            (valid, [active[0] | {"origin": "8,16,512"}, *active[1:]]),
        ):
            with self.assertRaises(ValueError):
                check_clock_tower(bad, states)

    def test_palace_bridge_requires_defeat_motion_and_support(self):
        active = [
            {"frame": str(n), "time": str(time), "ground": ground}
            for n, (time, ground) in enumerate(
                [(3000, "1022"), (6500, "1022"), (13000, "46")]
            )
        ]
        boss = "DAMAGE time=1000 entity=8 model=models/c_jabberwock.tik amount=10.000 health=-5.000\n"
        gate = "TRIGGER time=14000 entity=3 model=*17 thread=GnomeGuard\n"
        models = [
            f"MODEL frame={n} entity=46 parent=1023 angles={pitch},0.000,0.000 anim=0 name=*20\n"
            for n, pitch in enumerate(("345.000", "313.500", "270.000"))
        ]
        valid = boss + "".join(models) + gate
        check_drawbridge(valid, active)
        for bad in (
            valid.replace("-5.000", "5.000"),
            valid.replace("313.500", "314.000"),
            valid.replace("270.000", "275.000"),
            valid.replace("entity=46", "entity=47"),
            valid.replace(gate, "EXIT request exit\n" + gate),
        ):
            with self.assertRaises(ValueError):
                check_drawbridge(bad, active)

    def test_causeway_needs_every_wave_and_all_three_refills(self):
        watch = (
            "DEAD_TIME time=15000 seconds=20.000 events=12 animations=20\n"
            "EFFECT sound/item/watch/use_watch.wav\n"
        )
        pickup = "EFFECT sound/item/essence/super/mtespu.wav\n"
        waves = [
            f"TRIGGER time={time} entity=97 model=*{28 + i} thread=Spawner0{2 * i}\n"
            for i, time in enumerate([10000, 21000, 36000, 54000], 1)
        ]
        states = [
            {"time": time, "health": "100", "mana": "100", "origin": xyz}
            for time, xyz in zip(
                ("33000", "47000", "61000"),
                ("1704,4752,-704", "3992,3800,-704", "6096,1176,-640"),
                strict=True,
            )
        ]
        valid = waves[0] + watch + "".join(wave + pickup for wave in waves[1:])
        check_causeway(valid, states)
        for bad, active in (
            (valid.replace(waves[1], ""), states),
            (valid.replace("36000", "34000"), states),
            (valid.replace(pickup, "", 1), states),
            (valid, [states[0] | {"mana": "85"}, *states[1:]]),
            (valid, [*states[:2], states[1] | {"time": "65000"}]),
        ):
            with self.assertRaises(ValueError):
                check_causeway(bad, active)

    def test_keep_requires_the_three_mirror_positions_wins_and_returns(self):
        log = []
        rows = []

        def state(t, pos, yaw=None):
            rows.append({"frame": str(t), "time": str(t), "origin": pos})
            if yaw is not None:
                log.append(
                    f"MODEL frame={t} entity=79 parent=1023 origin=512.000,2456.000,-16.000 "
                    f"angles=0.000,{yaw:.3f},0.000 anim=0 pose=0 name=*42"
                )

        def trigger(t, model, thread):
            log.append(f"TRIGGER time={t} entity=5 model=*{model} thread={thread}")

        state(1, "512,3120,256", 315)
        trigger(2, 1, "Lever_Cat_Dialog")
        for n, (yaw, door, wrong, right) in enumerate(
            [
                (
                    59.996,
                    (18, "Door_Club_Close"),
                    (60, "Jabber_Club_Lose"),
                    (62, "Tweedle_Club_Win"),
                ),
                (
                    0,
                    (20, "Door_Diamond_Close"),
                    (23, "Hatter_Diamond_Lose"),
                    (21, "Jabber_Diamond_Win"),
                ),
                (
                    299.998,
                    (19, "Door_Spade_Close"),
                    (59, "Jabber_Spade_Lose"),
                    (58, "Hatter_Spade_Win"),
                ),
            ],
            1,
        ):
            t = n * 1000
            log.append(
                f"USE_OBJECT time={t} entity=1 model=models/lever.tik thread=Keep_Rotate_Mirror"
            )
            state(t + 1, "512,3068,288", yaw)
            state(t + 2, "512,-384,506")
            state(t + 3, "512,-384,515")
            trigger(t + 4, *door)
            trigger(t + 5, *wrong)
            trigger(t + 6, *right)
            state(t + 7, "512,-2100,576")
            state(t + 8, "512,3528,273")
        trigger(4000, 45, "Keep_Cheshire_Dead")
        text = "\n".join(log) + "\n"
        check_keep(text, rows)
        for before, after in [
            ("59.996", "61.000"),
            ("299.998", "0.000"),
            ("*42", "*43"),
            ("Keep_Rotate_Mirror", "Unused"),
            ("Jabber_Club_Lose", "Unused"),
            ("Jabber_Diamond_Win", "Tweedle_Diamond_Lose"),
            ("model=*58", "model=*59"),
            ("Keep_Cheshire_Dead", "Unused"),
        ]:
            with self.subTest(before=before), self.assertRaises(ValueError):
                check_keep(text.replace(before, after, 1), rows)
        for missing in ("1003", "2008", "3008"):
            with self.subTest(frame=missing), self.assertRaises(ValueError):
                check_keep(text, [s for s in rows if s["frame"] != missing])

    def test_facade_lift_needs_the_rise_and_the_full_turn(self):
        rows = [
            {"frame": str(i), "time": str(time), "cinematic": "1"}
            for i, time in enumerate((1400, 2150, 3650, 5300))
        ]
        motion = [(0, 0), (75, 51.2), (300, 204.8), (547.5, 13.76)]
        valid = "TRIGGER time=1000 entity=69 model=*14 thread=Facade_Lift\n" + "".join(
            f"MODEL frame={i} entity=70 parent=1023 origin=320.000,2976.000,{rise - 1580:.3f} "
            f"angles=0.000,{yaw:.3f},0.000 anim=0 pose=0 name=*15\n"
            for i, (rise, yaw) in enumerate(motion)
        )
        check_facade_lift(valid, rows)
        for text, active in (
            (valid.replace("*14", "*18"), rows),
            (valid.replace("*15", "*16", 1), rows),
            (valid.replace("13.760", "0.000"), rows),
            (valid.replace("-1505.000", "-1515.000"), rows),
            (valid, [*rows[:-1], rows[-1] | {"time": "5150"}]),
            (valid, [*rows[:-1], rows[-1] | {"cinematic": "0"}]),
        ):
            with self.assertRaises(ValueError):
                check_facade_lift(text, active)

    def test_water_requires_three_switches_and_completed_moves(self):
        rises = [
            f"TRIGGER time={time} entity=41 model=*{model} thread=MoveWater{i}\n"
            f"WATER time={time + 5000} model=*11 z={z}.000\n"
            for i, (time, model, z) in enumerate(
                [(5950, 12, -392), (13250, 10, -136), (20550, 13, 120)], 1
            )
        ]
        valid = "".join(rises)
        check_water(valid)
        for bad in (
            rises[-1],
            rises[1] + rises[0] + rises[2],
            valid.replace("*12", "*13"),
            valid.replace("10950", "10900"),
            valid.replace("-136", "-137"),
            valid.replace("WATER time=25550", "EXIT request \nWATER time=25550"),
        ):
            with self.assertRaises(ValueError):
                check_water(bad)
        snarks = "".join(
            f"DAMAGE time=500 entity={i} model=models/c_snark.tik amount=44 health=-19\n"
            for i in range(4)
        )
        refill = "AIR time=19000 until=39000\n"
        full = snarks + rises[0] + rises[1] + refill + rises[2]
        check_encounter("tower2", full)
        for bad in (
            full.replace(refill, ""),
            full.replace("39000", "24000"),
            full.replace("entity=3 ", "entity=2 "),
            snarks + valid + refill,
        ):
            with self.assertRaises(ValueError):
                check_encounter("tower2", bad)

    def test_lever_scripts_and_tea_party(self):
        def lever(name):
            return f"USE_OBJECT time=42 entity=8 model=models/lever.tik thread={name}\n"

        castle = lever("cinema_ring_bell_thread") + lever("cinema_raise_water_thread")
        check_encounter("wchess1", castle)
        with self.assertRaises(ValueError):
            check_encounter("wchess1", castle.replace("lever.tik", "switch.tik"))

        fish = "".join(
            f"DAMAGE time=1 entity={i} model=models/c_snark.tik amount=31.250 health=-6.250\n"
            for i in (88, 89)
        )
        gate, exit_gate = lever("OpenRobodoors"), lever("OpenEnd")
        inbound = "AIR time=1000 until=21000\n"
        outbound = "AIR time=42000 until=62000\n"
        check_encounter("hedge2", fish + inbound + gate + outbound + exit_gate)
        for bad in (
            inbound + gate + outbound + exit_gate,
            fish + inbound + outbound + exit_gate,
            fish + inbound + outbound + gate + exit_gate,
            fish + inbound + gate + outbound.replace("62000", "42000") + exit_gate,
            fish + inbound + exit_gate + outbound + gate,
        ):
            with self.assertRaises(ValueError):
                check_encounter("hedge2", bad)

        def trigger(model, name):
            return f"TRIGGER time=100 entity=19 model=*{model} thread={name}\n"

        gears = lever("Gear_Bridge_Two") + lever("Gear_Bridge_One")
        route = (
            gears
            + lever("Open_ClockRoom_Door")
            + trigger(95, "Hatter1_Cinema1")
            + lever("Open_Port")
            + trigger(78, "Hatter1_Cinema2")
            + trigger(20, "extendo")
        )
        tea = "".join(
            trigger(model, f"cube_{i}")
            for i, model in enumerate([134, 34, 132, 133], 1)
        )
        end = lever("stop_clock")
        check_encounter("hatter1", route + tea + end)
        for bad in (
            end,
            route.removeprefix(gears) + tea + end,
            route.replace("Cinema1", "Cinema2") + tea + end,
            route + tea.replace("cube_4", "cube_2") + end,
            route + tea.replace("*34 ", "*134 ") + end,
            route + tea + "EXIT request source=hatter1\n" + end,
        ):
            with self.assertRaises(ValueError):
                check_encounter("hatter1", bad)

    def test_hatter_must_fall_between_the_gong_and_rescue(self):
        bridge = "TRIGGER time=1 entity=67 model=*39 thread=drawbridgeMove\n"
        dial = "TRIGGER time=2 entity=23 model=*3 thread=hatter_cat\n"
        hit = "DAMAGE time=3 entity=77 model=models/c_madhatter.tik amount=8.750 health=-7.500\n"
        rescue = "TRIGGER time=4 entity=99 model=*51 thread=Hatter2_Gryphon_Cinema1\n"
        check_encounter("hatter2", bridge + dial + hit + rescue)
        for bad in (
            bridge + rescue,
            bridge + dial + rescue + hit,
            bridge + hit + dial + rescue,
            bridge + dial + hit.replace("-7.500", "1.250") + rescue,
        ):
            with self.assertRaises(ValueError):
                check_encounter("hatter2", bad)

    def test_queen_battles_require_damage_and_the_scripted_deaths(self):
        log = """FULL_STATS time=0 health=100 mana=100
FULL_STATS time=400 health=100 mana=100
TRIGGER time=500 entity=7 model=*18 thread=QLair_Cinema1
MODEL frame=1 entity=46 parent=47 origin=0,0,0 world=1,2,3 name=models/c_queen1.tik
MODEL frame=2 entity=46 parent=47 origin=0,0,0 world=4,5,6 name=models/c_queen1.tik
DAMAGE time=600 entity=46 model=models/c_queen1.tik amount=10 health=1090
QUEEN time=700 entity=46 model=models/c_queen1.tik state=PAIN_TO_WOUNDED health=1090
DAMAGE time=800 entity=46 model=models/c_queen1.tik amount=1091 health=-1
FULL_STATS time=900 health=100 mana=100
FULL_STATS time=1000 health=100 mana=100
ARCHIVE write slot=q time=1100 health=100 mana=100 origin=-1080,3928,893 velocity=0,0,0 angles=0,45,0
TRIGGER time=1200 entity=67 model=*27 thread=MoveQueen4
TRIGGER time=1300 entity=61 model=*21 thread=MoveQueen1
TRIGGER time=1400 entity=50 model=*20 thread=MoveQueen1
TRIGGER time=1500 entity=62 model=*22 thread=MoveQueen2
TRIGGER time=1600 entity=63 model=*23 thread=MoveQueen2
TRIGGER time=1700 entity=64 model=*24 thread=MoveQueen3
DAMAGE time=1800 entity=57 model=models/c_q2_body.tik amount=50 health=1050
DAMAGE time=1900 entity=57 model=models/c_q2_body.tik amount=100 health=950
QUEEN time=2000 entity=57 model=models/c_q2_body.tik state=START_DEATH health=950
QUEEN time=2100 entity=57 model=models/c_q2_body.tik state=DEATH health=950
"""
        self.assertEqual(check_queens(log, "q"), 2100)
        for old, new in (
            ("world=4,5,6", "world=1,2,3"),
            ("health=-1", "health=1"),
            ("origin=-1080", "origin=1080"),
            ("MoveQueen4", "MoveQueen1"),
            ("amount=100 health=950", "amount=1 health=1049"),
            ("time=2100 entity=57", "time=2100 entity=58"),
            ("state=DEATH", "state=FIGHT"),
        ):
            with self.subTest(old=old), self.assertRaises(ValueError):
                check_queens(log.replace(old, new), "q")

    def test_queen_refills_require_health_on_each_bank(self):
        states = []
        for origin in ("-120,3784,912", "960,4896,904", "-16,5768,972"):
            for health in ("80", "100"):
                states.append(
                    {"origin": origin, "health": health, "time": str(len(states))}
                )
        check_essences(states, 0)
        for change in ({"origin": "0,0,0"}, {"health": "90"}):
            with self.assertRaises(ValueError):
                check_essences([*states[:-1], states[-1] | change], 0)

    def test_ending_must_reach_credits_and_return_to_main(self):
        log = """trFMV::play(), playing ending.roq
Playing mp3
INPUT frame=10 sample ending
NATIVE frame=10 client=9 server=0
NATIVE frame=11 client=9 server=0
ROQ end frames=3 fps=30 bytes=100 size=100
MENU forced=main
MENU forced=credits
INPUT frame=12 sample credits
NATIVE frame=12 client=1 server=0 menu=1 gui=1
INPUT frame=13 down Escape
MENU return=main
INPUT frame=14 up Escape
INPUT frame=15 sample main-menu
NATIVE frame=15 client=1 server=0 menu=1 gui=1
"""
        check_credits(log, (3, 30, 100))
        for old, new in (
            ("bytes=100", "bytes=99"),
            ("frames=3", "frames=2"),
            ("forced=credits", "forced=main"),
            ("frame=12 sample", "frame=10 sample"),
            ("return=main", "return=credits"),
            ("gui=1", "gui=0"),
            ("Playing mp3", "INPUT frame=10 down Escape\nPlaying mp3"),
        ):
            with self.subTest(old=old), self.assertRaises(ValueError):
                check_credits(log.replace(old, new), (3, 30, 100))

    def test_transition_evidence(self):
        rows = route()[:2]

        def frame(i, t, n):
            return (
                f"NATIVE frame={n} client=8 server=2 valid=1 entities=8 "
                f"map=maps/{rows[i]['destination']}.bsp time={t} origin={rows[i]['origin']} "
                "skill=1 health=80 mana=100 held=Knife inventory=Knife"
            )

        target = rows[1]["destination"]
        pair = f"source=gvillage target={target}"
        text = "\n".join(
            (
                "playing opening.roq",
                "Server: gvillage",
                frame(0, 950, 1),
                "CONTROL time=1000 move=127,0,0 buttons=0",
                "ARCHIVE write slot=gvillage0000",
                frame(0, 1050, 2),
                "CHANGELEVEL source=gvillage model=*13 time=1050",
                f"EXIT request {pair} time=1050",
                f"EXIT commit {pair} time=2100",
                f"Server: {target}",
                frame(1, 850, 3),
                "ARCHIVE write slot=pandemonium0000",
                frame(1, 1800, 4),
            )
        )
        self.assertEqual(len(validate(text, rows, False)), 2)
        for old, new in (
            ("EXIT commit", "missing"),
            ("model=*13", "model=*14"),
            ("origin=-3378", "origin=-3320"),
            ("$player_start", "$wrong"),
            ("held=Knife", "held="),
            ("CONTROL", "PROBE"),
            ("CONTROL", "INPUT frame=2 cmd god\nCONTROL"),
            ("health=80", "health=0"),
            ("server=2", "server=0"),
            ("Server: gvillage", "Server: gvillage\nServer: gvillage"),
        ):
            with self.subTest(old=old, new=new), self.assertRaises(ValueError):
                validate(
                    text.replace(old, new, 1 if old != "held=Knife" else 2), rows, False
                )


if __name__ == "__main__":
    unittest.main()
