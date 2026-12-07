"""Survey the pinned Alice reconstruction against 2000 and 2011 Windows images.

Search complete emitted .text sections with only i386 COFF relocations masked.
This is a candidate inventory, not a matching-decompilation progress counter.
"""

import argparse
import csv
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import xml.etree.ElementTree as ET
from bisect import bisect_left
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from struct import unpack_from as get

from alias_evidence import compare_aliases
from match_overlays import renderer_source, vc6_compatibility
from probe_pmove import ROOT, coff, image, sections, u32, verify

REV = "9266deaeffdd553f525b863ee0f1ca5936e5c6d0"
PINS = json.loads((ROOT / "decomp/builds.json").read_text())
PROJECTS = ("alice", "cgamex86", "fgamex86")


def load(path, build, name):
    return verify(
        (path / name).read_bytes(), PINS[build]["images"][name]["sha256"], name
    )


def archive_members(data):
    """Read the Microsoft librarian's long-name table and i386 members."""
    if not data.startswith(b"!<arch>\n"):
        raise ValueError("not a COFF library")
    p = 8
    while p < len(data):
        key = data[p : p + 16].strip()
        size = int(data[p + 48 : p + 58])
        body = data[p + 60 : p + 60 + size]
        p += 60 + size + size % 2
        if key == b"//":
            names = body
        elif key != b"/":
            name = names[int(key[1:]) :].split(b"\0", 1)[0].split(b"\\")[-1].decode()
            yield name, body


def functions(data):
    machine, count, _, ptr, ns, opt, _ = get("<HHIIIHH", data)
    if machine != 0x14C or opt:
        raise ValueError("expected i386 COFF")
    names = defaultdict(list)
    except_list = None
    i = 0
    while i < ns:
        raw, val, sec, kind, _, aux = get("<8sIhHBB", data, ptr + 18 * i)
        if raw[:4] == bytes(4):
            start = ptr + ns * 18 + u32(raw, 4)
            raw = data[start : data.index(b"\0", start)]
        if raw == b"__except_list" and sec == val == 0:
            except_list = i
        if sec > 0 and val == 0 and kind == 32:
            names[sec].append(raw.rstrip(b"\0").decode("latin1"))
        i += 1 + aux
    for idx, (seg, _, blob, reloc, nr) in enumerate(sections(data, 20, count), 1):
        if seg != b".text" or len(names[idx]) != 1:
            continue
        pos = 0
        parts = []
        absolute = []
        for off, target, kind in sorted(
            get("<IIH", data, reloc + 10 * j) for j in range(nr)
        ):
            if kind not in (6, 20) or off < pos or off + 4 > len(blob):
                raise ValueError("unsupported relocation")
            # The x86 SEH chain head is at FS:[0]. Require the actual zero
            # bytes here. This absolute constant has no PE base fixup.
            if kind == 6 and target == except_list and u32(blob, off) == 0:
                continue
            if kind == 6:
                absolute.append(off)
            if off > pos:
                parts.append((pos, blob[pos:off]))
            pos = off + 4
        if pos < len(blob):
            parts.append((pos, blob[pos:]))
        yield (
            names[idx][0],
            len(blob),
            tuple(sorted(parts, key=lambda p: -len(p[1]))),
            tuple(absolute),
        )


def matcher(data):
    pe = u32(data, 60)
    count, size = get("<H12xH", data, pe + 6)
    start = pe + 24 + size
    for i, (name, rva, raw, _, _) in enumerate(sections(data, start, count)):
        if name == b".text":
            base = u32(data, pe + 52) + rva
            text = raw[: u32(data, start + 40 * i + 8)]
            break
    else:
        raise ValueError("no PE text")
    fixups = sorted(image(data)[1]) if u32(data, pe + 24 + 96 + 5 * 8 + 4) else None

    @lru_cache(None)
    def find(length, parts, absolute):
        if sum(len(b) for _, b in parts) < 24 or len(parts[0][1]) < 5:
            return "short"
        offset, anchor = parts[0]
        hit = None
        i = 0
        while (i := text.find(anchor, i)) >= 0:
            p = i - offset
            i += 1
            if not 0 <= p <= len(text) - length or not all(
                text.startswith(b, p + off) for off, b in parts[1:]
            ):
                continue
            if hit is not None:
                return "multiple"
            hit = base + p
        if hit is None:
            return "absent"
        if fixups is not None:
            lo, hi = bisect_left(fixups, hit), bisect_left(fixups, hit + length)
            if fixups[lo:hi] != [hit + x for x in absolute]:
                return "fixups"
        return hit

    return len(text), find


def union(spans):
    end = total = 0
    for start, size in sorted(spans):
        total += max(0, start + size - max(start, end))
        end = max(end, start + size)
    return total


def project(stage, module, vc9):
    xml = ET.parse(stage / "vs2008" / (module + ".vcproj"))
    tool = "/Tool[@Name='VCCLCompilerTool']"
    common = xml.find(".//Configuration[@Name='Release|Win32']" + tool)
    for node in xml.findall(".//File"):
        rel = node.get("RelativePath").replace("\\", "/")
        if not rel.endswith((".cpp", ".c")):
            continue
        props = common.attrib.copy()
        opt = node.find("FileConfiguration[@Name='Release|Win32']" + tool)
        if opt is not None:
            props.update(opt.attrib)
        inline = (
            "0"
            if "/Ob0" in props.get("AdditionalOptions", "")
            else props["InlineFunctionExpansion"]
        )
        flags = [
            "/c",
            "/O" + ("d" if props["Optimization"] == "0" else props["Optimization"]),
            "/Ob" + inline,
            "/MT",
            "/Gy",
            "/GF",
            "/GR",
        ]
        if vc9:
            flags += ["/EHsc", "/GS-", "/D_VC80_UPGRADE=0x0600"]
        else:
            flags += ["/GX"]
            if rel.endswith("/tr_draw.c"):
                # The generated splash headers exceed VC6's default compiler heap.
                flags.append("/Zm500")
            if rel.endswith(".cpp"):
                flags += ["/FImath.h"]
        flags += ["/D" + s for s in props["PreprocessorDefinitions"].split(";") if s]
        flags += [
            "/I" + s.replace("\\", "/")
            for s in props["AdditionalIncludeDirectories"].split(";")
        ]
        yield rel, flags


def stage_sources(repo, stage, vc9):
    data = subprocess.check_output(["git", "-C", repo, "archive", REV, "src", "vs2008"])
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        archive.extractall(stage, filter="data")
    if not vc9:
        # VC6 cannot parse the specialized friend syntax. Its implicitly generated
        # EventVar assignment takes a non-const reference. This is a compile-only
        # compatibility experiment, never a patch to the upstream checkout.
        for name, a, b, n in [
            ("class.h", b" <>(", b"(", 4),
            (
                "container.h",
                b"objlist[numobjects] = obj;",
                b"objlist[numobjects] = const_cast<Type &>( obj );",
                1,
            ),
        ]:
            path = stage / "src/common" / name
            content = path.read_bytes()
            if content.count(a) != n:
                raise ValueError(f"unexpected input in {name}")
            path.write_bytes(content.replace(a, b))


def compile_project(args, stage, module, vc9, *, unit=None):
    def compile_one(item):
        rel, flags = item
        stem = Path(rel).name
        obj = stage / (module + "-" + stem + ".obj")
        cmd = [args.cl.resolve(), *flags, "/FoZ:" + str(obj).replace("/", "\\"), rel]
        env = {**os.environ, "MSVC_VER": "msvc9" if vc9 else "msvc6.3"}
        if vc9:
            env["CRIMSON_MSVC_ROOT"] = str(args.vc9.resolve() / "VC")
            env["CRIMSON_MATCH_INCLUDE_OVERLAY"] = str(
                args.vc9.resolve() / "WinSDK" / "Include"
            )
        p = subprocess.run(
            cmd,
            cwd=stage / "vs2008",
            check=False,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        if p.returncode or not obj.exists():
            profile = "vc9" if vc9 else "vc6"
            (args.out / (profile + "-" + module + "-" + stem + ".log")).write_bytes(
                p.stdout
            )
            return stem, None
        return stem, obj.read_bytes()

    with ThreadPoolExecutor(args.jobs) as pool:
        inputs = project(stage, module, vc9)
        if unit is not None:
            inputs = (item for item in inputs if Path(item[0]).stem == unit)
        return list(pool.map(compile_one, inputs))


def loading_headers(repo, stage, remaster):
    # The upstream generator checks alice.exe's hash and writes to its own
    # src/ tree. Run only the reviewed version in the temporary checkout.
    script = stage / "extract_assets.py"
    data = subprocess.check_output(
        ["git", "-C", repo, "show", REV + ":extract_assets.py"]
    )
    script.write_bytes(
        verify(
            data,
            "7d9d59977df91e4b5b398dc4bd1c6862e31b30df753c49b6a874b6831cbc401c",
            script.name,
        )
    )
    subprocess.run(
        [sys.executable, "-I", script, remaster.resolve() / "bin/alice.exe"],
        check=True,
        cwd=stage,
        stdout=subprocess.DEVNULL,
    )


def scan(build, module, data, objects, ledger, details):
    size, find = matcher(data)
    all_spans = set()
    for unit, obj in objects:
        if obj is None:
            ledger.writerow([build, module, unit, "failed"] + [0] * 8)
            continue
        counts = Counter()
        spans = set()
        for name, length, parts, absolute in functions(obj):
            result = find(length, parts, absolute)
            if isinstance(result, int):
                spans.add((result, length))
                result = f"0x{result:08x}"
                counts["unique"] += 1
            else:
                counts[result] += 1
            details.writerow(
                [
                    build,
                    module,
                    unit,
                    name,
                    length,
                    sum(len(v) for _, v in parts),
                    result,
                ]
            )
        all_spans.update(spans)
        ledger.writerow(
            [
                build,
                module,
                unit,
                "compiled",
                sum(counts.values()),
                counts["short"],
                counts["multiple"],
                counts["absent"],
                counts["fixups"],
                counts["unique"],
                len({a for a, _ in spans}),
                union(spans),
            ]
        )
    print(
        build,
        module,
        "objects",
        sum(b is not None for _, b in objects),
        "/",
        len(objects),
        "starts",
        len({a for a, _ in all_spans}),
        "spans",
        union(all_spans),
        "/",
        size,
        flush=True,
    )


def compare_renderer(library, objects, path):
    """Compare named code contributions before linking, including short ones."""
    by_stem = defaultdict(list)
    for unit, obj in objects:
        by_stem[Path(unit).stem].append((unit, obj))
    counts = Counter()
    resolved_counts = Counter()
    label_count = 0
    with path.open("x") as out:
        writer = csv.writer(out, delimiter="\t", lineterminator="\n")
        writer.writerow(
            [
                "member",
                "symbol",
                "bytes",
                "relocs",
                "result",
                "local_labels",
                "resolved_result",
            ]
        )
        for member, original in archive_members(library):
            if not any(functions(original)):
                continue
            [(unit, rebuilt)] = by_stem[Path(member).stem]
            compiler = 0x00847809 if unit.endswith(".cpp") else 0x00837809
            before, _ = coff(original, compiler)
            after = coff(rebuilt, compiler)[0] if rebuilt else {}
            resolved = coff(original, compiler, resolve_labels=True)[0]
            candidate = (
                coff(rebuilt, compiler, resolve_labels=True)[0] if rebuilt else {}
            )
            for obj, bodies in [(original, before), (rebuilt, after)]:
                if obj and len(bodies) != sum(1 for _ in functions(obj)):
                    raise ValueError(f"ambiguous function identities in {member}")
            for name, (blob, refs) in before.items():
                if rebuilt is None:
                    result = "compile-failed"
                elif name not in after:
                    result = "missing"
                elif blob != after[name][0]:
                    result = "bytes-differ"
                elif refs != after[name][1]:
                    result = "references-differ"
                else:
                    result = "equal"
                checked = result
                local = sum(isinstance(t, tuple) for _, t, _ in resolved[name][1])
                if result in ("equal", "references-differ"):
                    checked = (
                        "equal"
                        if resolved[name] == candidate[name]
                        else "references-differ"
                    )
                writer.writerow(
                    [member, name, len(blob), len(refs), result, local, checked]
                )
                counts[result] += 1
                label_count += local
                resolved_counts[checked] += 1
    print("renderer pre-link", dict(counts), flush=True)
    print(
        "renderer resolved",
        dict(resolved_counts),
        label_count,
        "local references",
        flush=True,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--cl", type=Path, default=ROOT.parent / "crimson/tools/match/cl.sh")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--demo", type=Path, help="extracted demo directory")
    p.add_argument("--disc", type=Path, help="disc 1 directory")
    p.add_argument("--remaster", type=Path, help="2011 Alice1 directory")
    p.add_argument("--vc9", type=Path, help="VC for Python root with VC/ and WinSDK/")
    args = p.parse_args()
    if not (args.demo or args.disc or args.remaster):
        p.error("supply an image set")
    if args.vc9 and not args.remaster:
        p.error("--vc9 requires --remaster")
    args.out.mkdir()
    with (
        (args.out / "units.tsv").open("w") as units,
        (args.out / "candidates.tsv").open("w") as rows,
    ):
        ledger, details = [
            csv.writer(f, delimiter="\t", lineterminator="\n") for f in [units, rows]
        ]
        ledger.writerow(
            [
                "build",
                "module",
                "unit",
                "status",
                "sections",
                "short",
                "multiple",
                "absent",
                "fixups",
                "unique",
                "starts",
                "span_bytes",
            ]
        )
        details.writerow(
            ["build", "module", "unit", "symbol", "bytes", "fixed", "result"]
        )
        if args.remaster:
            library = load(args.remaster, "win-2011", "lib/renderer.lib")
            scan(
                "win-2011",
                "renderer.lib",
                load(args.remaster, "win-2011", "bin/alice.exe"),
                list(archive_members(library)),
                ledger,
                details,
            )
        for vc9 in [False, True]:
            targets = (
                [("win-2011", args.remaster, "bin/")]
                if vc9
                else [
                    ("disc-2000", args.disc, "base/"),
                    ("demo-2000", args.demo, "demo/"),
                ]
            )
            if not any(path for _, path, _ in targets) or (vc9 and not args.vc9):
                continue
            with tempfile.TemporaryDirectory() as tmp:
                stage = Path(tmp)
                stage_sources(args.source, stage, vc9)
                if args.remaster:
                    loading_headers(args.source, stage, args.remaster)
                if vc9:
                    renderer_source(stage)
                else:
                    vc6_compatibility(stage, args.vc9)
                for mod in PROJECTS:
                    objects = compile_project(args, stage, mod, vc9)
                    if not any(b for _, b in objects):
                        raise RuntimeError(f"no {mod} objects, check logs")
                    if vc9 and mod == "alice":
                        compare_renderer(library, objects, args.out / "renderer.tsv")
                    for build, path, prefix in targets:
                        if not path:
                            continue
                        name = (
                            (("bin/" if vc9 else "") + "alice.exe")
                            if mod == "alice"
                            else prefix + mod + ".dll"
                        )
                        data = load(path, build, name)
                        if build == "demo-2000" and mod == "alice":
                            compare_aliases(data, dict(objects)["alias.c"])
                        scan(
                            build,
                            mod,
                            data,
                            objects,
                            ledger,
                            details,
                        )


if __name__ == "__main__":
    main()
