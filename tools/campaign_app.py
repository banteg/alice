"""Replay a completed input journal in the signed application without test hooks."""

import argparse
import tempfile
from pathlib import Path

from campaign import check_slots, reopen, route, saves, validate
from control import events
from playtest import MEDIA, ROOT, check_run
from session import drive, require
from verify_install import audit_app


def records(text):
    return [
        line
        for line in text.splitlines()
        if line.startswith(
            ("INPUT ", "Server: ", "ARCHIVE ", "trFMV::play()", "NATIVE audio ")
        )
    ]


def play(binary, edition, reference, out, restore):
    media = ROOT / ".local/refs" / MEDIA[edition]
    journal = reference / "input.txt"
    actions = list(events(journal))
    require(actions, f"No input events in {journal}")
    frames, final = actions[-1]
    require(
        final == "sample main-menu"
        and all(not op.startswith("capture ") for _, op in actions),
        "Expected a completed easy input journal",
    )
    source = (reference / "game.log").read_text()
    visits = validate(source, route(), False, media)
    # The packaged build reports every input tick, plus frame 1 and each
    # 60th frame. Compare all fields including angle, inventory and velocity.
    wanted = {1, *range(60, frames + 1, 60), *(n for n, _ in actions)}
    expected = {
        int(r["frame"]): r
        for r in check_run(source, frames)
        if int(r["frame"]) in wanted
    }
    require(expected.keys() == wanted, "Incomplete automation log")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        profile = Path(tmp)
        rows, text = drive(
            binary,
            media,
            profile,
            out,
            "campaign",
            frames,
            ["+set", "sensitivity", "5", "+set", "m_yaw", "0.02"],
            level=None,
            script=journal,
            voices=("effects", "music", "dialog", "cinematic"),
            timeout=3600,
        )
        require(rows.keys() == wanted, "Missing input or periodic samples in the app")
        for frame, row in rows.items():
            if row != expected[frame]:
                raise ValueError(
                    f"{edition} diverged at tick {frame}\n{row}\n{expected[frame]}"
                )
        require(
            records(text) == records(source), "Inputs, saves, movies or audio differ"
        )
        check_slots(profile, visits)
        if restore:
            reopen(binary, media, profile, out, text, visits)
    count = len(list(saves(visits)))
    print(
        f"PASS {edition} app: {frames} ticks, {len(rows)} equal samples, credits to main menu"
        + (f", {count} fresh restores" if restore else ""),
        flush=True,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--app", type=Path, default=ROOT / "build/Alice.app")
    p.add_argument("--reference", type=Path, default=ROOT / "build/campaign")
    p.add_argument("--edition", choices=MEDIA)
    p.add_argument("--out", type=Path, default=ROOT / "build/campaign-app")
    p.add_argument("--restore", action="store_true")
    args = p.parse_args()
    app = args.app.resolve()
    binary = app / audit_app(app)
    for edition in [args.edition] if args.edition else MEDIA:
        reference = args.reference.resolve() / edition / "input/easy"
        play(binary, edition, reference, args.out.resolve() / edition, args.restore)
    audit_app(app)


if __name__ == "__main__":
    main()
