"""Rebuild the shared Alice1-decomp movement unit for a pair of Windows DLLs.

Use VC6 for the 2000 demo and disc, or VC9 for the 2011 rerelease.
Writes TSV to stdout and a reference audit to stderr. See tools/README.md.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from struct import unpack_from
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "fgame/bg_pmove.c": "ee077328a31b154c96de657cf537f7449c8d4abd9a7ee37f7b131620f57cc7cc",
    "fgame/bg_public.h": "275598d3913b82812d5eb37c1a201c04d836f78f37e5e39c486746c2d30ef232",
    "qcommon/q_shared.h": "4267d4ce64172644755e0f29a3da485d7074cc1dcd8fc4416016e5b2c022aab7",
}
ADJUSTED = "61fd87040927fb89afe849a1682c4fd1899f97093fb45d165aaf922fab20d609"
DIR32, REL32 = 6, 20


def verify(data, expected, name):
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"wrong SHA-256 for {name}, expected {expected}")
    return data


def adjust(data):
    # These are hypotheses about the source, based on x87 operand sizes and
    # evaluation order. No changes to object code or code generation flags.
    lines = data.splitlines(keepends=True)
    for n in (372, 997):
        lines[n - 1] = lines[n - 1].replace(b"1.0", b"1.0f")
    lines[649] = re.sub(
        rb"scale \* (pml\.\w+\[i\] \* pm->cmd\.\w+)", rb"scale * (\1)", lines[649]
    )
    return verify(b"".join(lines), ADJUSTED, "adjusted bg_pmove.c")


def compile_obj(cl, cwd, define, vc9):
    flags = [
        "/c",
        "/O2",
        "/Ob1",
        "/MT",
        "/Gy",
        "/DNDEBUG",
        "/DWIN32",
        "/D_LIB",
        "/D_MBCS",
        "/I../qcommon",
    ]
    env = {**os.environ, "MSVC_VER": "msvc6.3"}
    if vc9:
        env.update(
            MSVC_VER="msvc9",
            CRIMSON_MSVC_ROOT=str(vc9.resolve() / "VC"),
            CRIMSON_MATCH_INCLUDE_OVERLAY=str(vc9.resolve() / "WinSDK/Include"),
        )
        flags += ["/GF", "/GR", "/EHsc", "/GS-", "/D_VC80_UPGRADE=0x0600"]
    subprocess.run(
        [cl, *flags, "/D" + define, "/Fobg_pmove.obj", "bg_pmove.c"],
        cwd=cwd,
        check=True,
        env=env,
        stdout=sys.stderr,
    )
    return (cwd / "bg_pmove.obj").read_bytes()


def u32(data, off):
    return unpack_from("<I", data, off)[0]


def sections(data, start, count):
    for i in range(count):
        name, _vs, rva, size, off, reloc, _, nr = unpack_from(
            "<8sIIIIIIH", data, start + i * 40
        )
        yield name.rstrip(b"\0"), rva, data[off : off + size] if off else b"", reloc, nr


def coff(data, expected_compiler, *, resolve_labels=False):
    """Optionally compare VC9 jump-table labels by their actual section offset."""
    machine, count, _, table, ns, opt, _ = unpack_from("<HHIIIHH", data)
    if machine != 0x14C or opt:
        raise ValueError("expected an i386 COFF object")
    names, functions, constants = {}, {}, {}
    labels = {}
    chunks = list(sections(data, 20, count))
    i = 0
    compiler = None
    while i < ns:
        raw, value, section, kind, storage, aux = unpack_from(
            "<8sIhHBB", data, table + 18 * i
        )
        if raw[:4] == bytes(4):
            off = table + 18 * ns + u32(raw, 4)
            raw = data[off : data.index(b"\0", off)]
        name = names[i] = raw.rstrip(b"\0").decode()
        if resolve_labels and re.fullmatch(r"\$LN[0-9]+", name):
            # Names can recur in other functions. Use the COFF symbol index.
            labels[i] = (section, value, kind, storage, aux)
        if name == "@comp.id":
            compiler = value
        if section > 0 and kind == 32 and value == 0:
            functions[section] = name
        if section > 0 and kind == 0 and not name.startswith("."):
            seg, _, blob, _, _ = chunks[section - 1]
            if seg in (b".data", b".rdata") and blob:
                constants[name] = (section, value, blob)
        i += 1 + aux

    if compiler != expected_compiler:
        raise ValueError(f"expected @comp.id {expected_compiler:#x}, got {compiler!r}")
    bodies = {}
    for index, (seg, _, blob, ptr, count) in enumerate(chunks, 1):
        if seg != b".text":
            continue
        relocs = []
        for i in range(count):
            pos, target, kind = unpack_from("<IIH", data, ptr + 10 * i)
            if kind not in (DIR32, REL32):
                raise ValueError(f"unexpected relocation type {kind}")
            symbol = names[target]
            if target in labels:
                section, offset, ty, storage, aux = labels[target]
                if (
                    section != index
                    or offset >= len(blob)
                    or ty
                    or storage not in (3, 6)  # STATIC, LABEL
                    or aux
                    or kind != DIR32
                    or pos + 4 > len(blob)
                    or u32(blob, pos)
                ):
                    raise ValueError(f"unexpected local label relocation {symbol}")
                symbol = (storage, offset)
            relocs.append((pos, symbol, kind))
        bodies[functions[index]] = (blob, sorted(relocs))
    return bodies, constants


def image(data):
    pe = u32(data, 60)
    count, size = unpack_from("<H12xH", data, pe + 6)
    base = u32(data, pe + 52)
    parts = {
        name: (base + rva, blob)
        for name, rva, blob, _, _ in sections(data, pe + 24 + size, count)
    }
    # Read the PE's own base fixups independently of the compiler's COFF rows.
    reloc = parts[b".reloc"][1]
    limit = u32(data, pe + 24 + 96 + 5 * 8 + 4)
    highlow = set()
    i = 0
    while i < limit:
        page, length = unpack_from("<II", reloc, i)
        if length < 8 or i + length > limit:
            raise ValueError("bad PE relocation block")
        for j in range(i + 8, i + length, 2):
            entry = unpack_from("<H", reloc, j)[0]
            if entry >> 12 == 3:
                highlow.add(base + page + (entry & 4095))
        i += length
    return parts, highlow


def unique_hit(text, blob, relocs):
    pattern = []
    last = 0
    for pos, _, _ in relocs:
        if pos < last or pos + 4 > len(blob):
            raise ValueError("bad COFF relocation offset")
        pattern.extend([re.escape(blob[last:pos]), b".{4}"])
        last = pos + 4
    pattern.append(re.escape(blob[last:]))
    # Lookahead counts overlapping hits too.
    hits = re.finditer(b"(?=" + b"".join(pattern) + b")", text, re.DOTALL)
    first = next(hits, None)
    return first.start() if first and next(hits, None) is None else None


def audit(dll, data, original, adjusted):
    parts, highlow = image(data)
    base, text = parts[b".text"]
    if adjusted is None:
        bodies, constants = coff(original, 0x00837809)
        raw = bodies
    else:
        raw, _ = coff(original, 0x000A20FF)
        bodies, constants = coff(adjusted, 0x000A20FF)
    if raw.keys() != bodies.keys() or len(bodies) != 31:
        raise ValueError("unexpected emitted function set")
    refs, starts, offsets = defaultdict(list), {}, {}
    direct, total, raw_bytes, fixups = 0, 0, 0, 0
    for name, (blob, relocs) in bodies.items():
        before = unique_hit(text, *raw[name])
        start = unique_hit(text, blob, relocs) if adjusted is not None else before
        if start is None or (before is not None and before != start):
            raise ValueError(f"{dll} {name} has no stable unique candidate")
        va = starts[name] = base + start
        offsets[name] = before
        if before is not None:
            direct += 1
            raw_bytes += len(raw[name][0])
        total += len(blob)
        absolute = {va + p for p, _, k in relocs if k == DIR32}
        if highlow.intersection(range(va, va + len(blob))) != absolute:
            raise ValueError(f"{name} disagrees with the PE's HIGHLOW fixups")
        fixups += len(absolute)
        for p, symbol, kind in relocs:
            target = u32(text, start + p) - u32(blob, p)
            if kind == REL32:
                target += va + p + 4
            refs[symbol].append(target & 0xFFFFFFFF)

    # Reconstruct one address per symbol including calls to other functions.
    # For initialized data, check the entire containing section at its inferred VA.
    counts = Counter()
    blocks = {}
    external = {}
    for sym, targets in refs.items():
        addr = targets[0]
        if len(set(targets)) != 1:
            raise ValueError(f"inconsistent addresses for {sym}")
        if sym in starts:
            if addr != starts[sym]:
                raise ValueError(f"wrong internal target for {sym}")
            counts["internal"] += len(targets)
        elif sym in constants:
            index, offset, blob = constants[sym]
            where = addr - offset
            if blocks.setdefault(index, where) != where:
                raise ValueError(f"noncontiguous data for {sym}")
            if not any(
                a <= where and b[where - a : where - a + len(blob)] == blob
                for a, b in parts.values()
            ):
                raise ValueError(f"data mismatch for {sym} at {where:#x}")
            counts["data"] += len(targets)
        else:
            external[sym] = addr
            counts["inferred"] += len(targets)
    end = 0
    for name in sorted(starts, key=starts.get):
        start = starts[name]
        if start < end:
            raise ValueError("overlapping candidates")
        blob, relocs = bodies[name]
        end = start + len(blob)
        print(
            dll,
            name,
            f"0x{start:08x}",
            len(blob),
            len(relocs),
            "unique" if offsets[name] is not None else "miss",
            "unique" if adjusted is not None else "n/a",
            sep="\t",
        )
    print(
        f"{dll}: unmodified {direct}/{len(raw)} ({raw_bytes} section bytes), "
        f"audited {len(starts)}/{len(bodies)} ({total} section bytes), "
        f"{fixups} HIGHLOW, {sum(counts.values())} references to {len(refs)} symbols, "
        f"{dict(counts)}, {len(blocks)} data sections",
        file=sys.stderr,
    )
    return [
        f"{dll}\t{n}\t{a:#010x}\t{len(refs[n])}\n" for n, a in sorted(external.items())
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", type=Path, required=True, help="Alice1-decomp at 9266dea"
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", type=Path, help="Windows alice_demo.exe")
    source.add_argument("--demo-dir", type=Path, help="extracted demo with demo/ DLLs")
    source.add_argument("--disc", type=Path, help="2000 disc root with base/ game DLLs")
    source.add_argument(
        "--remaster", type=Path, help="2011 Alice1 root with bin/ game DLLs"
    )
    parser.add_argument(
        "--vc9", type=Path, help="VC for Python root with VC/ and WinSDK/"
    )
    parser.add_argument(
        "--cl", type=Path, default=ROOT.parent / "crimson/tools/match/cl.sh"
    )
    parser.add_argument(
        "--inferred",
        type=Path,
        help="Create a TSV of targets still requiring identification",
    )
    args = parser.parse_args()
    if bool(args.remaster) != bool(args.vc9):
        parser.error("--remaster and --vc9 must be used together")
    key = "win-2011" if args.remaster else "disc-2000" if args.disc else "demo-2000"
    prefix = {"win-2011": "bin/", "disc-2000": "base/", "demo-2000": "demo/"}[key]
    build = json.loads((ROOT / "decomp/builds.json").read_text())[key]
    try:
        if args.demo:
            verify(args.demo.read_bytes(), build["sha256"], args.demo)
            with ZipFile(args.demo) as archive:
                images = {
                    name: archive.read(name)
                    for name in build["images"]
                    if name.endswith(".dll")
                }
        else:
            images = {
                name: (
                    (args.disc or args.remaster or args.demo_dir) / name
                ).read_bytes()
                for name in build["images"]
                if name.endswith(".dll")
            }
        with tempfile.TemporaryDirectory() as tmp:
            for name, digest in SOURCES.items():
                dest = Path(tmp) / name
                dest.parent.mkdir(exist_ok=True)
                dest.write_bytes(
                    verify((args.source / "src" / name).read_bytes(), digest, name)
                )
            pmove = Path(tmp) / "fgame/bg_pmove.c"
            original = pmove.read_bytes()
            print(
                "image",
                "symbol",
                "va",
                "section_bytes",
                "relocs",
                "unmodified",
                "adjusted",
                sep="\t",
            )
            inferred = ["image\tcandidate\tinferred_va\treferences\n"]
            for dll, define in [
                ("fgamex86.dll", "GAME_DLL"),
                ("cgamex86.dll", "CGAME_DLL"),
            ]:
                name = prefix + dll
                data = verify(images[name], build["images"][name]["sha256"], name)
                pmove.write_bytes(original)
                before = compile_obj(args.cl.resolve(), pmove.parent, define, args.vc9)
                after = None
                if not args.vc9:
                    pmove.write_bytes(adjust(original))
                    after = compile_obj(args.cl.resolve(), pmove.parent, define, None)
                inferred.extend(audit(dll, data, before, after))
            if args.inferred:
                with args.inferred.open("x") as out:
                    out.writelines(inferred)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
