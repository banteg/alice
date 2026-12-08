"""Verify accelerated input rehearsals against a fully drawn campaign journal."""

import argparse
import tempfile
from itertools import zip_longest
from pathlib import Path

from control import BINARY, drive, events
from playtest import MEDIA, ROOT
from session import require


def observations(text, *, arrival=None):
    # compare() requests one extra model sample for the arrival screenshot.
    # Retain the model observations explicitly requested by the route.
    extra = f"MODEL frame={arrival} " if arrival is not None else None
    return [
        line
        for line in text.splitlines()
        if (extra is None or not line.startswith(extra))
        and line.startswith(
            (
                "NATIVE frame=",
                "CONTROL ",
                "EFFECT ",
                "ALIAS ",
                "TURN ",
                "DAMAGE ",
                "FULL_STATS ",
                "AIR ",
                "CHESS ",
                "TRIGGER ",
                "CHANGELEVEL ",
                "USE_OBJECT ",
                "WATER ",
                "DEAD_TIME ",
                "WALL_BREAK ",
                "QUEEN ",
                "MENU ",
                "ROQ end ",
                "trFMV::play()",
                "MODEL frame=",
                "ARCHIVE ",
                "EXIT ",
                "SCRIPT map ",
            )
        )
    ]


def compare(binary, edition, reference, out, interval):
    journal = reference / "input.txt"
    actions = list(events(journal))
    frames, action = actions[-1]
    require(
        action in ("sample control", "sample main-menu"),
        "Use a complete campaign journal",
    )
    # The player is gone by the time credits roll. Compare the last active
    # model sample before the ending, then play the remaining menu actions.
    player = frames
    if action == "sample main-menu":
        player = max(n for n, op in actions if op == "sample models")
    extra = [] if (player, "sample models") in actions else [(player, "sample models")]
    expected = observations((reference / "game.log").read_text())
    image = out / "arrival.png"
    image.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        with drive(
            edition,
            Path(temp),
            out,
            binary=binary,
            limit=frames + 5,
            draw_every=interval,
        ) as game:
            # Keep all game actions identical. Ask for a real render on the
            # last tick even when it is between the regularly drawn frames.
            actions.append((frames, f"capture {image}"))
            game.replay_events([*(row for row in actions if row[0] <= player), *extra])
            require(
                game.state["client"] == "8"
                and game.models.get(0, {}).get("origin") == game.state["origin"],
                f"Player model and client origin disagree at tick {player}",
            )
            if player < frames:
                game.replay_events((n - player, op) for n, op in actions if n > player)
        require(image.stat().st_size > 4096, f"Missing capture in {out}")
    actual = observations(
        (out / "game.log").read_text(), arrival=frames if extra else None
    )
    for i, (a, b) in enumerate(zip_longest(expected, actual), 1):
        require(a == b, f"Record {i} differs in {edition}\nexpected {a}\nobserved {b}")
    print(
        f"PASS {edition}: {frames} ticks, {len(actual)} equal records, drawing every {interval} ticks",
        flush=True,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--reference", type=Path, default=ROOT / "build/campaign")
    p.add_argument("--out", type=Path, default=ROOT / "build/seek")
    p.add_argument("--interval", type=int, default=60)
    args = p.parse_args()
    if not 2 <= args.interval <= 240:
        p.error("--interval must be between 2 and 240 ticks")
    for edition in MEDIA:
        reference = (args.reference / edition / "input/easy").resolve()
        out = (args.out / edition).resolve()
        require(out != reference, "Keep rehearsal and reference logs separate")
        compare(args.binary, edition, reference, out, args.interval)


if __name__ == "__main__":
    main()
