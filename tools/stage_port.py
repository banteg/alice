"""Reproduce a native working tree from the pinned, unmodified reconstruction."""

import argparse
import re
import tempfile
from pathlib import Path

from audio_policy import policy
from render_fixes import renderer
from survey import ROOT, project, stage_sources
from widescreen import widescreen

import overlays


def write(dest, data):
    if not dest.exists() or dest.read_bytes() != data:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)


def replace(text, old, new, count=1):
    found = text.count(old)
    if found != count:
        raise ValueError(f"Expected {count} instances of {old!r}, found {found}")
    return text.replace(old, new)


def region(text, start, end, new):
    a = text.index(start)
    b = text.index(end, a)
    return text[:a] + new + "\n" + text[b:]


def bind_gl(source):
    """Generate the 336 core bindings from qgl.h. Keep extension pointers optional."""
    start = source.index(b"// extensions will")
    end = source.index(b"// windows systems", start)
    names = re.findall(rb"\*\s*qgl(\w+)\s*\)", source[end:])
    if len(names) != 336 or len(set(names)) != 336:
        raise ValueError("Unexpected core GL bindings in renderer/qgl.h")
    output = bytearray(b"#pragma once\n#include <SDL3/SDL_opengl.h>\n")
    output += source[start:end]
    output += b'#include "targets.h"\n'
    for name in names:
        target = name in (b"DrawBuffer", b"Viewport", b"Scissor", b"ReadPixels")
        output += (
            b"#define qgl" + name + (b" Targets_" if target else b" gl") + name + b"\n"
        )
    return bytes(output)


def redirect_random(files):
    # Only redirect the recovered CRT uses. Q_rand(seed) is independent.
    for pattern, name, expected in (
        (rb"\bsrand(?=\s*\()", b"AliceSeed", 2),
        (rb"\brand(?=\s*\()", b"AliceRandom", 23),
        (rb"\bRAND_MAX\b", b"ALICE_RAND_MAX", 7),
    ):
        total = 0
        for path, data in files.items():
            files[path], count = re.subn(pattern, name, data)
            total += count
        if total != expected:
            raise ValueError(f"{name!r}: expected {expected} sites, found {total}")


def sources(stage, automation):
    root = stage / "src"
    files = {
        path.relative_to(root).as_posix(): path.read_bytes().replace(b"\r\n", b"\n")
        for path in root.rglob("*")
        if path.is_file() and path.suffix.lower() in (".c", ".cpp", ".h", ".inl")
    }
    overlays.apply(files, "port")
    redirect_random(files)
    files["renderer/qgl.h"] = bind_gl(files["renderer/qgl.h"])
    for rel, data in files.items():
        text = widescreen(rel, data.decode("latin1"), replace)
        files[rel] = renderer(rel, text, replace, region).encode("latin1")
    files["audio_policy.inc"] = policy(
        files["win32/win_snd.c"].decode("latin1")
    ).encode("latin1")
    if automation:
        overlays.apply(files, "automation")
    return files


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--source", type=Path, default=ROOT / ".local/upstream")
    p.add_argument("--automation", action="store_true")
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        stage_sources(args.source, stage, True)
        files = sources(stage, args.automation)
        cmake = []
        for project_name, module in [
            ("fgamex86", "game"),
            ("cgamex86", "client"),
            ("alice", "engine"),
        ]:
            cmake.append("set(" + module + "_sources")
            for path, _ in project(stage, project_name, True):
                rel = path.removeprefix("../src/")
                if rel.startswith("win32/"):
                    continue
                if rel not in files:
                    raise ValueError(rel)
                cmake.append('  "${src}/' + rel + '"')
            cmake.append(")")
        files["projects.cmake"] = ("\n".join(cmake) + "\n").encode()
        for rel, data in files.items():
            write(args.out / rel, data)


if __name__ == "__main__":
    main()
