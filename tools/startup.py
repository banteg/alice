"""Replay the original studio logos, optional console title and New Game."""

import argparse
import re
import tempfile
from pathlib import Path

from check_widescreen import crop, pixels
from control import BINARY, events
from playtest import MEDIA, ROOT
from session import SCRIPTS, distance, drive, require

LOGOS = ["ealogo.roq", "roguelogo.roq"]


def play(binary, out, edition, language, width, button, skip=False):
    out.mkdir(parents=True, exist_ok=True)
    name = f"{edition}-{language}-{width}"
    picture = out / f"{name}-title.png"
    actions = ["268 sample ea"]
    if skip:
        actions += ["280 down Escape", "282 up Escape"]
    actions += ["390 sample rogue", "510 sample ready", f"520 capture {picture}"]
    if button:
        # A spare hotkey must leave the title alone. The press which
        # dismisses it must never click through to New Game.
        actions += ["532 down F4", "535 up F4", "546 sample idle"]
        if button == "start":
            actions += ["550 pad attach", "561 pad start 1", "564 pad start 0"]
        elif button == "mouse":
            actions += ["550 move 160 43", "561 press 1", "564 release 1"]
        else:
            actions += [f"561 down {button}", f"564 up {button}"]
    for tick, action in events(SCRIPTS / "title.txt"):
        if language == "fr" and action in ("down W", "up W"):
            action = action[:-1] + "Z"
        actions.append(f"{tick + 330} {action}")
    script = out / f"{name}.txt"
    script.write_text("\n".join(actions) + "\n")
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        rows, log = drive(
            binary,
            ROOT / ".local/refs" / MEDIA[edition],
            Path(tmp),
            out,
            name,
            1040,
            ["+set", "ui_originalIntro", "1", "+set", "ui_consoleTitle", "1"],
            script=script,
            language=language,
            size=f"{width}x480",
            audio=True,
        )
    movies = re.findall(r"^trFMV::play\(\), playing (\S+)", log, re.MULTILINE)
    require(
        movies == (LOGOS[:1] if skip else LOGOS) + ["opening.roq"]
        and rows["ea"]["client"] == "9"
        and rows["ea"]["intro"] == "4"
        and (
            skip or (rows["rogue"]["client"] == "9" and rows["rogue"]["intro"] == "5")
        ),
        f"{name}: unexpected movie sequence {movies}",
    )
    expect_title = "1" if button else "0"
    require(
        rows["ready"]["title"] == expect_title
        and (not button or rows["idle"]["title"] == "1")
        and rows["title"]["title"] == "0"
        and rows["title"]["menu"] == rows["title"]["gui"] == "1",
        f"{name}: failed to reach the main menu",
    )
    require(
        rows["movie"]["client"] == "9"
        and rows["arrival"]["cinematic"] == "1"
        and rows["control"]["cinematic"] == "0"
        and distance(rows["control"], rows["moved"]) > 100,
        f"{name}: New Game did not yield control",
    )
    return pixels(picture)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--out", type=Path, default=ROOT / "build/startup")
    args = p.parse_args()
    play(args.binary, args.out, "disc-2000", "en", 640, None)
    narrow = play(args.binary, args.out, "win-2011", "en", 640, "Return")
    wide = play(args.binary, args.out, "win-2011", "en", 1120, "start", skip=True)
    # Equal height means a 1:1 crop of the same image. Omit the mouse
    # pointer and localized button text. Sampling a fractional texture
    # coordinate on a different viewport can round a channel by one.
    center = crop(wide, 1120, 240, 640)
    start, end = 60 * 640 * 3, 340 * 640 * 3
    require(
        max(abs(x - y) for x, y in zip(center[start:end], narrow[start:end])) <= 1
        and any(narrow[start:end])
        and not any(crop(wide, 1120, 0, 130))
        and not any(crop(wide, 1120, 990, 130)),
        "Title artwork is stretched, off center or spilling into the side bars",
    )
    for lang, key in (("de", "mouse"), ("fr", "Space"), ("es", "Escape")):
        play(args.binary, args.out, "win-2011", lang, 854, key)
    print("PASS studio logos, skip, localized title, disc fallback and six New Games")


if __name__ == "__main__":
    main()
