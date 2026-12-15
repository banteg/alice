"""Exercise the Keep's actual room triggers, including two answers in one tick."""

import re
from functools import partial
from zipfile import ZipFile

from control import BINARY, drive
from playtest import check_parser, editions, temporary_profile
from session import require, vector

# Place the player at each room's entrance to touch its normal door trigger.
# Each answer activates the corresponding brush. The room scripts decide
# whether to process it, send Alice back or open the exit.
ROOMS = (
    ("Club", "512 -2120 580", "Tweedle", "*32"),
    ("Diamond", "-2068 256 580", "Jabber", "*25"),
    ("Spade", "3182 297 580", "Hatter", "*28"),
)
FACES = ("Hatter", "Jabber", "Tweedle")


def answer(room, who):
    return "F" + str(2 + len(FACES) * room + FACES.index(who))


def setup(profile, media, retail):
    start = ["+set", "developer", "1"]
    if retail:
        start += ["+set", "com_retailData", "1"]
    helpers = []

    def bind(key, body):
        label = f"Test{key}"
        start.extend(["+bind", str(key), "testthread", label])
        helpers.append("void " + label + "() { " + body + " }")

    for i, (suit, point, _, _) in enumerate(ROOMS):
        bind(i + 1, f"$player.origin( '{point}' );")
        for who in FACES:
            bind(
                answer(i, who),
                f'trigger( "${who.lower()}_{suit.lower()}_hurt" );',
            )

    bind(4, "$player.origin( '512 3063 294' ); Keep_Rotate_Mirror();")
    bind(5, "$player.origin( '512 3528 260' );")
    right = 'trigger( "$tweedle_club_hurt" );'
    wrong = 'trigger( "$hatter_club_hurt" );'
    bind(6, wrong + right)
    bind(7, right + wrong)

    # Append test entry points to the map driver in a disposable profile.
    # Its #include still selects the unmodified retail cinematics file.
    (profile / "base").mkdir()
    with (
        ZipFile(media / "base/pak0.pk3") as pack,
        ZipFile(profile / "base/pak6_test.pk3", "w") as mod,
    ):
        name = "maps/keep.scr"
        mod.writestr(
            name, pack.read(name) + ("\r\n" + "\r\n".join(helpers) + "\r\n").encode()
        )
    return [*start, "+devmap", "keep$keep_start1"]


def press(game, key, ticks):
    game.step(2, f"down {key}")
    game.step(ticks - 2, f"up {key}")


def models(game):
    game.step(1, "sample models")
    return [m["name"] for m in game.models.values()]


def debris(names):
    return sum("obj_debris_rubble" in m for m in names)


def test_room(game, out, room, wrong, retail):
    suit, _, right, bust = ROOMS[room]
    press(game, room + 1, 12)
    # Look up at the portrait in the Club room for the matched captures.
    if room == 0 and not wrong:
        pitch, yaw, _ = vector(game.state, "angles")
        game.step(27, f"move {round((yaw + 90) * 10)} {round((-29 - pitch) * 10)}")
    else:
        game.step(27)
    require(bust in models(game), f"Missing {suit} bust")
    if wrong:
        press(game, answer(room, wrong), 4)
        press(game, answer(room, right), 16)
        require(vector(game.state)[1] > 3400, f"Missing {suit} return")
        return
    press(game, answer(room, right), 5)
    after = models(game)
    require((bust in after) == retail, f"Unexpected {suit} bust after win")
    require(debris(after) == (0 if retail else 4), f"Unexpected debris in {suit}")
    if room == 0:
        game.step(63, f"capture {out / 'club.png'}")
    else:
        game.step(63)


def run(
    binary,
    edition,
    media,
    out,
    *,
    retail=False,
    failure=None,
    together=None,
    retry=False,
):
    with (
        temporary_profile(out.parent) as profile,
        drive(
            edition,
            profile,
            out,
            binary=binary,
            start=setup(profile, media, retail),
            draw_every=120,
        ) as game,
    ):
        game.step(55)
        press(game, "Escape", 105)
        if together:
            press(game, 1, 40)
            press(game, together, 5)
            # Observe both side effects. A later teleport can hide a spurious win.
            require(
                debris(models(game)) == (4 if together == 7 else 0), "Wrong bust result"
            )
            game.step(26)
            require(
                (vector(game.state)[1] > 3400) == (together == 6),
                f"Wrong simultaneous result {out}",
            )
        if failure:
            test_room(game, out, *failure, retail)
        if retry:
            # Return to the lever and use the map's own mirror reset.
            press(game, 4, 214)
        if not together and (not failure or retry):
            for room in range(3):
                test_room(game, out, room, None, retail)
            require(game.state["cinematic"] == "1", "Missing Heart door scene")
            game.step(165)
            press(game, 5, 6)
            yaw = vector(game.state, "angles")[1]
            game.step(112, "down W", f"move {round((yaw - 90) * 10)} 0")
            require(
                vector(game.state)[1] > 4400 and game.state["cinematic"] == "1",
                "Could not walk through Heart door",
            )
        require(int(game.state["health"]) > 0, f"Player died in {out}")
    log = (out / "game.log").read_text(errors="replace")
    callbacks = re.findall(
        r"^TRIGGER time=(\d+) .* thread=(\w+_(?:Lose|Win))$", log, re.MULTILINE
    )
    threads = [name for _, name in callbacks]
    if together:
        order = ["Hatter_Club_Lose", "Tweedle_Club_Win"]
        require(
            threads == (order if together == 6 else order[::-1])
            and callbacks[0][0] == callbacks[1][0],
            f"Expected two callbacks in order {threads}",
        )
    else:
        expected = []
        if failure:
            room, who = failure
            suit, _, right, _ = ROOMS[room]
            expected.append(f"{who}_{suit}_Lose")
            if retail:
                expected.append(f"{right}_{suit}_Win")
        if not failure or retry:
            expected.extend(f"{right}_{suit}_Win" for suit, _, right, _ in ROOMS)
            require(
                "thread=Keep_Cheshire_Dead" in log, "Missing scene beyond the open door"
            )
        require(threads == expected, f"Expected {expected}, got {threads}")


if __name__ == "__main__":
    args = check_parser(__doc__, "keep", BINARY).parse_args()
    for edition, media, root in editions(args):
        trial = partial(run, args.binary, edition, media)
        for retail in (True, False):
            out = root / ("retail" if retail else "fixed")
            out.mkdir(exist_ok=True)
            trial(out / "solution", retail=retail)
            for room, (suit, _, right, _) in enumerate(ROOMS):
                for who in FACES:
                    if who != right:
                        trial(
                            out / f"{suit}-{who}",
                            retail=retail,
                            failure=(room, who),
                        )
        trial(root / "retry", failure=(0, "Hatter"), retry=True)
        for key in (6, 7):
            trial(root / f"same-tick-{key}", together=key)
        print(f"PASS {edition} six wrong choices, simultaneous answers, retry and exit")
