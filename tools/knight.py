"""Use the Pale Realm's directional triggers, including the losing moves."""

import re
from zipfile import ZipFile

from chess_course import COURSES, course, path_nodes
from control import BINARY, drive
from playtest import check_parser, editions, snapshots, temporary_profile
from session import require, vector

FROM_2 = "wwsnewnssw"
FROM_16 = "wwswwnnweneeeswws"
FROM_24 = "wwswwnnwens"
# Directions, final path nodes, remaining health, still a knight.
ROUTES = {
    "2-west": (FROM_2 + "w", (2, 1, 11, 10), 0, True),
    "2-east": (FROM_2 + "e", (2, 1, 11, 12), 0, True),
    "2-south": (FROM_2 + "s", (2, 1, 11, 4, 5), 100, False),
    "16-west": (FROM_16 + "w", (16, 11, 10), 0, True),
    "16-south": (FROM_16 + "s", (16, 11, 4, 5), 100, False),
    "26-south": ("wwswwnnweneeeswes", (25, 26, 18), 100, False),
    "20-south": (FROM_24 + "s", (24, 20, 16), 100, True),
    "20-east": (FROM_24 + "e", (24, 20, 21), 0, True),
    "solution": ("wwswwnnweneeee", COURSES["knight"], 100, False),
}


def move(game, direction):
    yaw = vector(game.state, "angles")[1]
    target = {"w": 180, "n": 90, "e": 0, "s": -90}[direction]
    delta = round(10 * ((yaw - target + 180) % 360 - 180))
    game.step(12, "down W", f"move {delta} 0")
    game.step(97, "up W")


def play(
    binary, edition, out, nodes, name, route, *, retail=False, mod=None, save=False
):
    letters, expected, health, active = route
    start = [
        "+set",
        "developer",
        "1",
        "+bind",
        "F8",
        "testthread",
        "cinema_knight_start_thread",
        "+devmap",
        "wchess1$wchess1_start1",
    ]
    if retail:
        start = ["+set", "com_retailData", "1", *start]
    trial = out / name
    with temporary_profile(out) as profile:
        if mod:
            (profile / "base").mkdir()
            with ZipFile(profile / "base/pak6_test.pk3", "w") as z:
                z.writestr("maps/cinematics/knight_puzzle.scr", mod)
        with drive(
            edition, profile, trial, binary=binary, start=start, draw_every=120
        ) as game:
            game.replay_events(
                [
                    (55, "down Escape"),
                    (58, "up Escape"),
                    (101, "down F8"),
                    (103, "up F8"),
                    (123, "down Escape"),
                    (125, "up Escape"),
                ]
            )
            game.step(80)
            for i, letter in enumerate(letters):
                if save and i == len(letters) - 1:
                    game.step(2, "down F4")
                    game.step(15, "up F4")
                move(game, letter)
        log = (trial / "game.log").read_text(errors="replace")
        states = [s for s in snapshots(log) if int(s["frame"]) > 172]
        visited = course(states, nodes)
        require(visited[-len(expected) :] == expected, f"{name} visited {visited}")
        buttons = re.findall(r"^TRIGGER .* thread=knight_\w+_thread", log, re.MULTILINE)
        require(
            len(buttons) == len(letters) and "Null game script" not in log,
            f"Invalid triggers in {name}",
        )
        changes = re.findall(r"^CHESS time=\d+ active=([01])", log, re.MULTILINE)
        require(changes == (["1"] if active else ["1", "0"]), f"{name} mode {changes}")
        require(int(states[-1]["health"]) == health, f"{name} health")
        if save:
            restore = trial / "restore"
            with drive(
                edition,
                profile,
                restore,
                binary=binary,
                start=["+loadgame", "quicksave"],
                draw_every=120,
            ) as game:
                game.step(110)
                move(game, letters[-1])
            log = (restore / "game.log").read_text(errors="replace")
            restored = course(snapshots(log), nodes)
            # A save already holds its compiled program. Load with defaults
            # even when the save came from an uncorrected installation.
            tail = expected[expected.index(11) :]
            require(
                "ARCHIVE read slot=quicksave " in log
                and restored[-len(tail) :] == tail
                and bool(re.search(r"^CHESS time=\d+ active=0$", log, re.MULTILINE))
                != active
                and int(game.state["health"]) == health,
                f"Restored {name} visited {restored}",
            )


if __name__ == "__main__":
    args = check_parser(__doc__, "knight", BINARY).parse_args()
    for edition, media, out in editions(args):
        nodes = path_nodes(media)["knight"]
        for name, route in ROUTES.items():
            play(args.binary, edition, out, nodes, name, route, save=name == "2-south")
        # Same size, different checksum. Keep mod and retail behavior, where
        # pressing south on arrival from 16 sends the piece east to 12.
        with ZipFile(media / "base/pak0.pk3") as z:
            script = z.read("maps/cinematics/knight_puzzle.scr")
        mod = script.replace(b"\r\n", b" \n", 1)
        original = (FROM_16 + "s", (16, 11, 12), 0, True)
        play(
            args.binary, edition, out, nodes, "retail", original, retail=True, save=True
        )
        play(args.binary, edition, out, nodes, "mod", original, mod=mod)
        print(f"PASS {edition} knight moves, solution, cold restore and overrides")
