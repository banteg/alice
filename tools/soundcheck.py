"""Exercise real scene, video and audio paths without playing sound on the desktop."""

import argparse
import subprocess
import tempfile
import wave
from array import array
from pathlib import Path

from playtest import MEDIA, ROOT, check

SCENES = {
    "menu": (360, [], ["music"]),
    "opening": (215, ["+cinematic", "opening.roq"], ["cinematic"]),
    "muted": (215, ["+cinematic", "opening.roq"], []),
    "village": (1360, ["+map", "gvillage"], ["effects", "music", "dialog"]),
}


def inspect_mix(path, log, voices):
    counts = next((s for s in log.splitlines() if s.startswith("NATIVE audio ")), None)
    if not counts:
        raise ValueError("No mixer report")
    channels = dict(word.split("=") for word in counts.split()[2:])
    if any(int(channels[v]) <= 0 for v in voices):
        raise ValueError(counts)
    with wave.open(str(path)) as f:
        if (f.getsampwidth(), f.getframerate(), f.getnchannels()) != (2, 48000, 2):
            raise ValueError("Incorrect audio format")
        if f.getnframes() * 4 != int(channels["bytes"]):
            raise ValueError("Incorrect audio duration")
        peak = 0
        different = False
        while block := f.readframes(48000):
            samples = array("h", block)
            peak = max(peak, max(samples), -min(samples))
            different |= samples[::2] != samples[1::2]
        if peak < 256 or not different:
            raise ValueError("Expected non-silent stereo audio")
    return counts


def run(binary, edition, scene):
    frames, commands, voices = SCENES[scene]
    folder = ROOT / "build/audio" / edition
    folder.mkdir(parents=True, exist_ok=True)
    log = folder / (scene + ".log")
    image = folder / (scene + ".png")
    audio = folder / (scene + ".wav")
    image.unlink(missing_ok=True)
    audio.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as profile, log.open("wb") as output:
        args = [
            binary,
            "--data",
            ROOT / ".local/refs" / MEDIA[edition],
            "--profile",
            profile,
            "--hidden",
            "--frames",
            str(frames),
            "--size",
            "800x600",
            "--capture",
            image,
            *(["--audio-dump", audio] if voices else []),
            "+set",
            "s_initsound",
            "1" if voices else "0",
            "+set",
            "fixedtime",
            "50",
            "+set",
            "com_maxfps",
            "250",
            "+set",
            "r_mode",
            "0",
            *commands,
        ]
        subprocess.run(
            args, check=True, stdout=output, stderr=subprocess.STDOUT, timeout=150
        )
    text = log.read_text(errors="replace")
    for marker in (
        "ERROR:",
        "FATAL:",
        "Audio decode failed",
        "Audio play failed",
        "AddressSanitizer:",
    ):
        if marker in text:
            raise ValueError(f"{marker} in {log}")
    if scene == "village":
        check(text, "gvillage", frames)
    if scene in ("opening", "muted") and (
        "playing opening.roq" not in text or "client=9 " not in text
    ):
        raise ValueError(f"Opening did not start. See {log}")
    if not image.is_file() or image.stat().st_size < 4096:
        raise ValueError(f"Missing frame for {scene}")
    if not voices and ("NATIVE audio " in text or audio.exists()):
        raise ValueError(f"Unexpected mix for disabled sound in {log}")
    report = (
        inspect_mix(audio, text, voices) if voices else "movie played without audio"
    )
    print(edition, scene, report, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=ROOT / "build/port/alice")
    p.add_argument("--edition", choices=MEDIA, default="win-2011")
    p.add_argument("--scene", choices=SCENES)
    options = p.parse_args()
    for name in [options.scene] if options.scene else SCENES:
        run(options.binary, options.edition, name)
