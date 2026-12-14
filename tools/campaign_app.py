"""Replay a completed input journal in the signed application without test hooks."""

import argparse
from pathlib import Path

import campaign_pad
from campaign import EASY_SETTINGS, check_slots, reopen, route, saves, validate
from control import events
from playtest import MEDIA, ROOT, check_run, temporary_profile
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


def reference_run(reference, media, controller=False):
    """Validate the automation journal and select the ticks a player reports."""
    journal = reference / "input.txt"
    actions = list(events(journal))
    require(actions, f"No input events in {journal}")
    frames, final = actions[-1]
    source = (reference / "game.log").read_text()
    path = route()
    if controller:
        require(final == "sample control", "Expected a completed gamepad journal")
        campaign_pad.check_inputs(actions)
        campaign_pad.check_play(source)
        path = path[: len(campaign_pad.LEGS) + 1]
    else:
        require(
            final == "sample main-menu"
            and all(not op.startswith(("capture ", "pad ")) for _, op in actions),
            "Expected a completed easy input journal",
        )
    visits = validate(source, path, media)
    # The packaged build reports every input tick, plus frame 1 and each
    # 60th frame. Compare all fields including angle, inventory and velocity.
    wanted = {1, *range(60, frames + 1, 60), *(n for n, _ in actions)}
    expected = {
        int(r["frame"]): r
        for r in check_run(source, frames)
        if int(r["frame"]) in wanted
    }
    require(expected.keys() == wanted, "Incomplete automation log")
    return journal, frames, source, visits, expected


def compare_samples(edition, rows, expected):
    require(rows.keys() == expected.keys(), "Missing input or periodic samples")
    for frame, row in rows.items():
        if row != expected[frame]:
            raise ValueError(
                f"{edition} diverged at tick {frame}\n{row}\n{expected[frame]}"
            )


def play(
    binary, edition, reference, out, restore, *, controller=False, keep_audio=False
):
    media = ROOT / ".local/refs" / MEDIA[edition]
    journal, frames, source, visits, expected = reference_run(
        reference, media, controller
    )
    out.mkdir(parents=True, exist_ok=True)
    with temporary_profile(out) as profile:
        rows, text = drive(
            binary,
            media,
            profile,
            out,
            "campaign",
            frames,
            []
            if controller
            else ["+set", "sensitivity", "5", "+set", "m_yaw", "0.02", *EASY_SETTINGS],
            level=None,
            script=journal,
            voices=("effects", "music", "dialog", "cinematic"),
            timeout=3600,
        )
        compare_samples(edition, rows, expected)
        require(
            records(text) == records(source), "Inputs, saves, movies or audio differ"
        )
        check_slots(profile, visits)
        if restore:
            reopen(binary, media, profile, out, text, visits)
    # Keep failed runs available for diagnosis, including restore failures.
    if not keep_audio:
        (out / "campaign.wav").unlink()
    count = len(list(saves(visits)))
    finish = "gamepad to fortress2" if controller else "credits to main menu"
    print(
        f"PASS {edition} app: {frames} ticks, {len(rows)} equal samples, {finish}"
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
    p.add_argument(
        "--keep-audio",
        action="store_true",
        help="Keep the validated campaign WAV on success",
    )
    p.add_argument(
        "--controller",
        action="store_true",
        help="Compare the gamepad route through three exits",
    )
    args = p.parse_args()
    app = args.app.resolve()
    binary = app / audit_app(app)
    for edition in [args.edition] if args.edition else MEDIA:
        reference = args.reference.resolve() / edition / "input"
        out = args.out.resolve() / edition
        if args.controller:
            out = out / "controller"
        reference = reference / ("controller" if args.controller else "easy")
        play(
            binary,
            edition,
            reference,
            out,
            args.restore,
            controller=args.controller,
            keep_audio=args.keep_audio,
        )
    audit_app(app)


if __name__ == "__main__":
    main()
