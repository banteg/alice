"""Drive an unmodified retail profile through SDL and check native player snapshots."""

import argparse
import math
import re
import struct
import subprocess
import tempfile
from pathlib import Path

from playtest import MEDIA, ROOT, check, check_run, snapshots
from soundcheck import inspect_mix

SCRIPTS = ROOT / "tests/port"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def pad_focus(log, frame):
    """Read the last widget activated before the requested controller action."""
    before, action, _ = log.partition(f"INPUT frame={frame} pad ")
    _, marker, record = before.rpartition("\nMENU focus=")
    require(action and marker, f"Missing controller action or focus at frame {frame}")
    return record.partition("\n")[0]


def vector(row, name="origin"):
    v = tuple(map(float, row[name].split(",")))
    require(len(v) == 3 and all(map(math.isfinite, v)), f"Invalid {name} in {row}")
    return v


def distance(a, b):
    return math.dist(vector(a), vector(b))


def same_player(saved, loaded):
    for field in ("map", "health", "skill"):
        require(saved[field] == loaded[field], f"Restored {field} differs")
    for field in ("origin", "angles"):
        require(
            math.dist(vector(saved, field), vector(loaded, field)) <= 0.01,
            f"Restored {field} differs from {saved[field]} at frame {loaded['frame']}",
        )


def save_header(profile, slot):
    header = (profile / "base/save" / f"{slot}.ssv").read_bytes()
    # Unsigned wall-clock seconds followed by signed server milliseconds.
    _, saved, comment, level, label = struct.unpack_from("<Ii64s64s64s", header)
    require(label.split(b"\0")[0].decode() == slot, "Wrong save slot")
    return saved, level.split(b"\0")[0].decode(), comment.split(b"\0")[0]


def archive_sample(text, action, slot):
    rows = [
        dict(pair.split("=", 1) for pair in line.split()[2:])
        for line in text.splitlines()
        if line.startswith(f"ARCHIVE {action} slot={slot} ")
    ]
    require(len(rows) == 1, f"Expected one {action} of {slot}")
    row = rows[0]
    for field in ("origin", "velocity", "angles"):
        vector(row, field)
    for field in ("time", "health", "mana"):
        int(row[field])
    return row


def save_files(profile, slot):
    base = profile / "base/save"
    for ext in ("sav", "ssv", "tga"):
        path = base / f"{slot}.{ext}"
        require(path.stat().st_size > 18, f"Empty {path.name}")
    thumbnail = (base / f"{slot}.tga").read_bytes()
    w, h, bits = struct.unpack_from("<HHB", thumbnail, 12)
    require(
        thumbnail[2] == 2
        and (w, h, bits) == (256, 256, 24)
        and len(thumbnail) == 18 + w * h * 3
        and len(set(thumbnail[18:])) > 32,
        "Expected a populated 256 × 256 save thumbnail",
    )


def drive(
    binary,
    media,
    profile,
    out,
    scene,
    frames,
    commands,
    level="gvillage",
    voices=(),
    *,
    script=None,
    size="640x480",
    step=50,
    audio=False,
    user_dir=None,
    language=None,
    timeout=180,
):
    out.mkdir(parents=True, exist_ok=True)
    log = out / f"{scene}.log"
    image = out / f"{scene}.png"
    mix = out / f"{scene}.wav"
    image.unlink(missing_ok=True)
    args = [binary]
    if language is not None:
        args += ["--language", language]
    if media is not None:
        args += ["--data", media]
    if user_dir is not None:
        args += ["--user-dir", user_dir]
    else:
        args += ["--profile", profile]
    args += [
        "--hidden",
        "--size",
        size,
        "--frames",
        str(frames),
        "--step",
        str(step),
        "--capture",
        image,
    ]
    if script is None:
        script = SCRIPTS / f"{scene}.txt"
    if script:
        args += ["--script", script]
    audio = audio or bool(voices)
    if audio:
        mix.unlink(missing_ok=True)
        args += ["--audio-dump", mix]
    args += [
        "+set",
        "r_mode",
        "0",
        "+set",
        "s_initsound",
        str(int(audio)),
        *commands,
    ]
    print(
        f"  {scene} → {log.relative_to(ROOT) if log.is_relative_to(ROOT) else log}",
        flush=True,
    )
    with log.open("wb") as f:
        subprocess.run(
            args, check=True, stdout=f, stderr=subprocess.STDOUT, timeout=timeout
        )
    text = log.read_text(errors="replace")
    for marker in (
        "ERROR:",
        "FATAL:",
        "Error while loading",
        "Audio decode failed",
        "Audio play failed",
        "AddressSanitizer:",
        "runtime error:",
    ):
        require(marker not in text, f"{marker} in {log}")
    if level is None:
        samples = check_run(text, frames)
    else:
        check(text, level, frames)
        samples = snapshots(text)
    require(image.stat().st_size > 4096, f"Missing frame for {scene}")
    if voices:
        inspect_mix(mix, text, voices)
    elif audio:
        require(
            "NATIVE audio " in text and mix.stat().st_size > 44, "Missing audio output"
        )
        mix.unlink()
    rows = {int(row["frame"]): row for row in samples}
    if level is None:
        # A campaign journal can repeat checkpoint names on several maps.
        return rows, text
    for frame, label in re.findall(
        r"^INPUT frame=(\d+) sample (.+)$", text, re.MULTILINE
    ):
        require(label not in rows, f"Duplicate checkpoint {label}")
        rows[label] = rows[int(frame)]
    return rows, text


def title(binary, media, profile, out):
    r, text = drive(
        binary,
        media,
        profile,
        out,
        "title",
        710,
        [],
        voices=("music", "cinematic", "effects"),
    )
    require(r["title"]["menu"] == r["title"]["gui"] == "1", "Missing title menu")
    require(
        "playing opening.roq" in text and r["movie"]["client"] == "9", "Missing movie"
    )
    require(
        r["arrival"]["cinematic"] == "1" and r["control"]["cinematic"] == "0",
        "Village cutscene did not yield control",
    )
    require(
        r["moved"]["skill"] == "1" and distance(r["control"], r["moved"]) > 100,
        "New game did not respond to W",
    )
    return "title → opening movie → village → walking"


def session(binary, media, profile, out):
    r, text = drive(
        binary,
        media,
        profile,
        out,
        "session",
        560,
        ["+map", "gvillage"],
        voices=("effects", "music"),
    )
    require(r["standing"]["cinematic"] == "0", "Cannot skip conversation")
    require(
        r["standing"]["ground"] != "1023"
        and r["airborne"]["ground"] == "1023"
        and vector(r["airborne"])[2] > vector(r["standing"])[2] + 32
        and r["landed"]["ground"] != "1023",
        "Jump or landing failed",
    )
    require(
        abs(vector(r["turned"], "angles")[1] - vector(r["landed"], "angles")[1]) > 5,
        "Mouse did not turn the camera",
    )
    require(distance(r["turned"], r["moved"]) > 100, "W did not move Alice")
    require(
        r["paused"]["menu"] == r["paused"]["gui"] == "1"
        and r[244]["time"] == r["paused"]["time"],
        "Pause menu did not freeze play",
    )
    require(
        r["resumed"]["menu"] == "0"
        and int(r["resumed"]["time"]) > int(r["paused"]["time"]),
        "Did not resume",
    )
    save_files(profile, "quicksave")
    require(text.count("Loading game...quicksave") == 2, "Expected two F1 loads")
    for suffix in ("", "-again"):
        changed, restored = r["changed" + suffix], r["restored" + suffix]
        require(distance(r["saved"], changed) > 50, "Did not leave saved position")
        require(
            int(restored["time"]) < int(changed["time"]),
            "Quickload did not rewind the server",
        )
        same_player(r["saved"], restored)
    resumed, _ = drive(
        binary,
        media,
        profile,
        out,
        "continue",
        140,
        ["+loadgame", "quicksave"],
        voices=("effects",),
    )
    same_player(r["saved"], resumed["restored"])
    require(
        distance(resumed["restored"], resumed["continued"]) > 50,
        "Cannot move after relaunch",
    )
    return f"jump, camera, walk, pause, two quickloads and relaunch at {r['saved']['origin']}"


def input_route(source, target, captures, *, controller=False):
    """Only controls and observations are allowed in a campaign traversal."""
    lines = []
    missing = set(captures)
    controls = (
        {"pad"} if controller else {"down", "up", "press", "release", "wheel", "move"}
    )
    for line in source.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        frame, action, arg = line.split(maxsplit=2)
        require(
            action == "sample" or action in controls,
            f"Non-input action in {source.name}: {line}",
        )
        lines.append(line)
        if action == "sample" and arg in missing:
            missing.remove(arg)
            captures[arg].unlink(missing_ok=True)
            lines.append(f"{frame} capture {captures[arg]}")
    require(not missing, f"Missing route markers {missing}")
    target.write_text("\n".join(lines) + "\n")
    return target


def campaign(binary, media, profile, out, *, controller=False):
    images = {
        label: out / f"{label}.png" for label in ("descent", "courtyard", "crossing")
    }
    name = "controller-village" if controller else "village-exit"
    script = input_route(
        SCRIPTS / f"{name}.txt", profile / "route.txt", images, controller=controller
    )
    r, text = drive(
        binary,
        media,
        profile,
        out,
        name,
        2410,
        [] if controller else ["+set", "sensitivity", "5", "+set", "m_yaw", "0.02"],
        "pandemonium$player_start",
        ("music", "cinematic", "effects", "dialog"),
        script=script,
    )
    require(
        r["title"]["menu"] == "1"
        and r["movie"]["client"] == "9"
        and "playing opening.roq" in text,
        "Did not start from New Game",
    )
    require(
        re.findall(r"^Server: (.*)$", text, re.MULTILINE)
        == ["gvillage", "pandemonium$player_start"],
        "Unexpected map sequence",
    )
    require(
        all(p.stat().st_size > 4096 for p in images.values()), "Missing route capture"
    )
    require(
        r["arrival"]["inventory"] == "" and r["courtyard"]["inventory"] == "Knife",
        "Missing village pickup",
    )
    for label in ("arrival", "inside", "descent", "ledge"):
        require(
            r[label]["map"] == "maps/gvillage.bsp" and r[label]["cinematic"] == "1",
            f"Missed village scene {label}",
        )
    leaving, arrived = r["leaving"], r["arrived"]
    if controller:
        require(
            r["crossing"]["ground"] == "1023"
            and r["walking"]["map"] == arrived["map"]
            and distance(r["walking"], r["stopped"]) > 100,
            "The stick did not carry Alice across the gap and into Pandemonium",
        )
        same_player(r["stopped"], arrived)
        # SDL's virtual joystick uses the entire signed range for triggers.
        # A value of zero would leave the trigger half pressed.
        held, released = text.split("pad righttrigger -32768\n")
        # The first reported usercmd was assembled before SDL pumped the
        # release. The very next command must be idle and stay released.
        masks = [
            int(x)
            for x in re.findall(r"^CONTROL .* buttons=(\d+)$", released, re.MULTILINE)
        ]
        require(
            "buttons=137" in held.split("pad righttrigger 32767\n")[1]
            and len(masks) > 1
            and not any(mask & 1 for mask in masks[1:]),
            "Right trigger remained held after release",
        )
    for field in ("skill", "health", "mana", "inventory", "held"):
        require(leaving[field] == arrived[field], f"Lost {field} on map change")
    require(
        arrived["skill"] == "1" and arrived["held"] == "Knife",
        "Unexpected arrival state",
    )
    slot = "pandemonium0000"
    save_files(profile, slot)
    saved, level, comment = save_header(profile, slot)
    require(
        level == "pandemonium"
        and comment.startswith(b"Starting ")
        and 0 < saved < int(arrived["time"]),
        "Missing automatic save",
    )
    folder = profile / "base/save"
    persistent = (folder / f"{slot}.spv").read_bytes()
    require(persistent, "Empty campaign state")
    # Make the fresh process recover its own copy from the slot.
    (folder / "current.spv").unlink()
    resume = SCRIPTS / "continue.txt"
    if controller:
        resume = input_route(
            SCRIPTS / "controller-continue.txt",
            profile / "resume.txt",
            {},
            controller=True,
        )
    resumed, log = drive(
        binary,
        media,
        profile,
        out,
        "autosave",
        140,
        ["+loadgame", slot],
        level,
        ("effects",),
        script=resume,
    )
    restored = resumed["restored"]
    require(
        f"Loading game...{slot}" in log and int(restored["time"]) > saved,
        "Did not reopen the automatic save",
    )
    require(
        (folder / "current.spv").read_bytes() == persistent,
        "Campaign state was not restored",
    )
    # The live map includes the requested spawn point. The save stores the BSP name.
    require(arrived["map"] == "maps/pandemonium$player_start.bsp", "Wrong entry")
    written = archive_sample(text, "write", slot)
    loaded = archive_sample(log, "read", slot)
    require(
        int(written["time"]) == saved and written == loaded,
        f"Archive state changed from {written} to {loaded}",
    )
    # The save is taken while Alice is still sliding. Reconnecting changes
    # subsequent friction steps. Measure the difference after she settles.
    drift = distance(arrived, restored)
    require(
        drift < 0.25 and vector(arrived, "angles") == vector(restored, "angles"),
        f"Unexpected settled position or view after restore ({drift:g} units)",
    )
    for field in ("skill", "health", "mana", "inventory", "held"):
        require(arrived[field] == restored[field], f"Lost {field} on restore")
    require(distance(restored, resumed["continued"]) > 50, "No movement after restore")
    return f"New Game → village exit → {slot} → relaunch, {restored['health']} health, settled delta {drift:.3f}"


SCENES = {"title": title, "session": session, "campaign": campaign}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=ROOT / "build/port/alice")
    p.add_argument("--edition", choices=MEDIA)
    p.add_argument("--scene", choices=SCENES)
    p.add_argument("--out", type=Path, default=ROOT / "build/sessions")
    args = p.parse_args()
    for edition in [args.edition] if args.edition else MEDIA:
        out = args.out.resolve() / edition
        out.mkdir(parents=True, exist_ok=True)
        for name in [args.scene] if args.scene else SCENES:
            with tempfile.TemporaryDirectory(dir=out) as profile:
                result = SCENES[name](
                    args.binary.resolve(),
                    ROOT / ".local/refs" / MEDIA[edition],
                    Path(profile),
                    out,
                )
                print(f"PASS {edition} {result}", flush=True)


if __name__ == "__main__":
    main()
