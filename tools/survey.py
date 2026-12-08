"""Survey the pinned Alice reconstruction against 2000 and 2011 Windows images.

Locate complete .text sections with i386 COFF relocations masked, then check
the operands independently where possible. Grades apply to code contributions.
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
from contextlib import ExitStack
from functools import lru_cache
from pathlib import Path

import confirmed
import dll_api
import renderer_blocks
import renderer_debug
import runtime_links
import string_exports
import system_imports
import vc6_runtime
import vtables
import xinput
from alias_evidence import compare_aliases
from call_targets import follow_calls, registered_check
from confirmed import union
from game_classes import HEADER as CLASS_HEADER
from game_classes import reject_missing_classes, verify_classes
from game_events import HEADER as EVENT_HEADER
from game_events import verify_events
from link_audit import Evidence, audit, contributions, image_parts, layout_rows
from match_overlays import (
    demo_interfaces,
    player_date,
    renderer_source,
    vc6_compatibility,
    vc6_game_events,
    vc9_editor,
    vc9_input,
)
from player_events import declarations, verify_player_events
from probe_pmove import ROOT, coff, image, u32, verify

REV = "9266deaeffdd553f525b863ee0f1ca5936e5c6d0"
PINS = json.loads((ROOT / "decomp/builds.json").read_text())
LAYOUTS = {
    "alice": {"_tess", "_glConfig", "_re", "_clc", "_cls", "?uii@@3Uuiimport_t@@A"},
    "cgamex86": {"_cgi", "_cgs"},
}
PROJECTS = ("alice", "cgamex86", "fgamex86")

# Whole-unit VC6 comparisons with the later Win32 project as a baseline.
# /Ob1 keeps Armor's factory and constructor separate. The other eight
# units gain 27 locations across the original images without losing an
# existing match or changing its address. See BUILDS.md for the limits.
VC6_EXPLICIT_INLINE = {
    "armor.cpp",
    "cg_predict.c",
    "cm_marks.c",
    "cm_test.c",
    "compiler.cpp",
    "ipfilter.cpp",
    "snd_mix.c",
    "sv_client.c",
    "sv_main.c",
}


def load(path, build, name):
    return verify(
        (path / name).read_bytes(), PINS[build]["images"][name]["sha256"], name
    )


def archive_members(data):
    """Read both short and long member names from a Microsoft library."""
    if not data.startswith(b"!<arch>\n"):
        raise ValueError("not a COFF library")
    names = b""
    p = 8
    while p < len(data):
        if data[p + 58 : p + 60] != b"`\n":
            raise ValueError("Invalid COFF archive member")
        key = data[p : p + 16].strip()
        size = int(data[p + 48 : p + 58])
        body = data[p + 60 : p + 60 + size]
        if len(body) != size:
            raise ValueError("Truncated COFF archive member")
        p += 60 + size + size % 2
        if key == b"//":
            names = body
        elif key == b"/":
            continue
        elif key.startswith(b"/"):
            name = names[int(key[1:]) :].split(b"\0", 1)[0].split(b"\\")[-1].decode()
            yield name, body
        else:
            yield key.removesuffix(b"/").decode("ascii"), body


def matcher(data, region):
    pe = u32(data, 60)
    base, text, _ = region
    fixups = sorted(image(data)[1]) if u32(data, pe + 24 + 96 + 5 * 8 + 4) else None

    def correct_fixups(address, length, absolute):
        if fixups is None:
            return True
        lo = bisect_left(fixups, address)
        hi = bisect_left(fixups, address + length)
        return fixups[lo:hi] == [address + x for x in absolute]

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
        if not correct_fixups(hit, length, absolute):
            return "fixups"
        return hit

    return len(text), find, correct_fixups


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
        if not vc9 and Path(rel).name in VC6_EXPLICIT_INLINE:
            if inline != "2":
                raise ValueError(f"Unexpected project inlining policy for {rel}")
            inline = "1"
        flags = [
            "/c",
            "/O" + ("d" if props["Optimization"] == "0" else props["Optimization"]),
            "/Ob" + inline,
            "/MT",
            "/Gy",
            "/GF",
            # The 2000 images have no class locators before the virtual
            # tables. Only the later engine and game use the project default.
            "/GR-" if not vc9 or props.get("RuntimeTypeInfo") == "false" else "/GR",
        ]
        if vc9:
            flags += ["/EHsc", "/GS-", "/D_VC80_UPGRADE=0x0600"]
            # Keep C13 records in each local object. The renderer library's
            # /Zi records point at a separate type server we do not have.
            if module == "alice" and (
                "/renderer/" in rel
                or Path(rel).name in {"win_gamma.c", "win_glimp.c", "win_qgl.c"}
            ):
                flags.append("/Z7")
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


def demo_output(located, image):
    """Check the two CRT diagnostics independently of the Com_Printf family."""
    text = image[b".text"]
    calls = defaultdict(set)
    sources = set()
    for body, address in located:
        for ref in body.refs:
            name = ref.symbol.name
            if name in ("_printf", "_fprintf"):
                calls[name].add(ref.target(body.code, address, text.raw, text.start))
                if name == "_printf":
                    sources.add((body.entry.name, ref.offset))
    if sources != {("_CL_Shutdown", 0x1C), ("_pw", 0x31)}:
        raise ValueError(f"Unexpected demo printf sites: {sources}")
    (printf,) = calls["_printf"]
    (fprintf,) = calls["_fprintf"]
    # VC6 _iob contains three consecutive 32-byte FILEs. The selected
    # stream has _IOWRT and descriptor 1, between stdin and stderr.
    pos = printf - text.start
    if text.raw[pos : pos + 3] != b"\x53\x56\xbe":
        raise ValueError("Missing demo printf stream load")
    stream = u32(text.raw, pos + 3)
    for i, flags in enumerate((0x101, 2, 2)):
        fields = flags.to_bytes(4, "little") + i.to_bytes(4, "little")
        if not image[b".data"].contains(stream + (i - 1) * 32 + 12, fields):
            raise ValueError("Demo printf does not use stdout")

    def callee(call):
        offset = call - text.start
        if text.raw[offset] != 0xE8:
            raise ValueError("Missing direct call in demo formatted output")
        return (call + 5 + u32(text.raw, offset + 1)) & 0xFFFFFFFF

    # Both wrappers set up buffering, format the arguments and flush.
    for a, b in ((0x11, 0xE), (0x22, 0x1F), (0x2B, 0x28)):
        if callee(printf + a) != callee(fprintf + b):
            raise ValueError("Demo printf and fprintf use different output routines")
    print(
        "Demo diagnostics: two printf calls, stdout and three shared helpers",
        flush=True,
    )


def string_calls(build, module, located, region, writer):
    """Record the actual callees, including the short string comparison wrappers."""
    counts = Counter()
    for body, address in located:
        for ref in body.refs:
            name = ref.symbol.name
            if name in ("__stricmp", "__strnicmp", "_Q_stricmp", "_Q_stricmpn"):
                target = ref.target(body.code, address, region.raw, region.start)
                counts[name, target] += 1
    for (name, target), count in sorted(counts.items()):
        writer.writerow([build, module, name, f"0x{target:08x}", count])


def scan(
    build,
    module,
    data,
    objects,
    ledger,
    details,
    links,
    issues,
    strings,
    callees,
):
    image_sections = image_parts(data)
    size, find, correct_fixups = matcher(data, image_sections[b".text"])
    located, rows, pending = [], [], []
    definitions = defaultdict(list)
    all_spans = set()
    for unit, obj in objects:
        if obj is None:
            ledger.writerow([build, module, unit, "failed"] + [0] * 8)
            continue
        counts = Counter()
        spans = set()
        for body in contributions(unit, obj):
            name = body.entry.name
            if body.entry.storage == 2:
                definitions[name].append(body)
            length, parts, absolute = body.signature()
            result = find(length, parts, absolute)
            if isinstance(result, int):
                located.append((body, result))
                spans.add((result, length))
                result = f"0x{result:08x}"
                counts["unique"] += 1
            else:
                counts[result] += 1
                if result in ("short", "multiple"):
                    pending.append((len(rows), body))
            rows.append(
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
    excluded = {}
    if (build, module) == ("demo-2000", "fgamex86"):
        located, excluded = reject_missing_classes(located)
    results, word_counts, conflicts = audit(located, image_sections)
    if build == "demo-2000" and module == "alice":
        demo_output(located, image_sections)
    if build.endswith("-2000"):
        string_calls(build, module, located, image_sections[b".text"], strings)
    called = dict(follow_calls(located, pending, image_sections, correct_fixups))
    exact = set()
    for i, row in enumerate(rows):
        level = results.get((row[2], row[3]))
        record = called.get(i)
        extra = ["-", "-", "-"]
        if record:
            extra = [f"0x{record.address:08x}", record.callers, record.evidence]
            if record.evidence == "equal":
                exact.add((record.address, row[4]))
                callees.writerow(
                    [
                        build,
                        module,
                        extra[0],
                        row[4],
                        record.callers,
                        row[6],
                        row[2],
                        row[3],
                    ]
                )
        grade = level.name.lower() if level is not None else "-"
        if (row[2], row[3]) in excluded:
            grade = "unregistered"
        details.writerow([*row, grade, *extra])
    if exact:
        additional = len({a for a, _ in exact} - {a for a, _ in all_spans})
        print(
            build,
            module,
            "additional call targets",
            additional,
            "bytes",
            union(all_spans | exact) - union(all_spans),
            flush=True,
        )

    cumulative = set()
    for level in Evidence:
        spans = [
            (addr, len(body.code))
            for body, addr in located
            if results[body.unit, body.entry.name] == level
        ]
        cumulative.update(spans)
        links.writerow(
            [
                build,
                module,
                level.name.lower(),
                word_counts[level],
                len(spans),
                len({a for a, _ in spans}),
                union(spans),
                len({a for a, _ in cumulative}),
                union(cumulative),
            ]
        )
    if cumulative != all_spans:
        raise ValueError("link audit lost candidates")
    for (level, key, actual, expected), site in sorted(conflicts.items()):
        unit, name, address, offset, count = site
        issues.writerow(
            [
                build,
                module,
                level.name.lower(),
                unit,
                name,
                f"0x{address:08x}",
                f"0x{offset:x}",
                key[2],
                f"0x{actual:08x}",
                "-" if expected is None else f"0x{expected:08x}",
                count,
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
    if module not in PROJECTS or (build, module) == ("disc-2000", "alice"):
        return None
    check = registered_check(
        located, definitions, exact, image_sections, correct_fixups
    )
    metadata = confirmed.Metadata()
    calls = [(body, called[i]) for i, body in pending if i in called]

    def finish(
        registered,
        vtable_writers,
        api,
        exports,
        runtime,
        runtime_rows,
        vc6_rows,
        imports,
    ):
        if imports is not None:
            imports.verify(
                build,
                module,
                data,
                located,
                image_sections[b".text"],
                correct_fixups,
                metadata,
            )
        if build == "win-2011":
            runtime.verify(
                module,
                located,
                image_sections[b".text"],
                find,
                correct_fixups,
                metadata,
                runtime_rows,
            )
        string_exports.verify(
            build,
            module,
            data,
            objects,
            located,
            image_sections,
            check,
            metadata,
            exports,
        )
        if build != "win-2011":
            vc6_runtime.verify(
                build,
                module,
                dict(objects)["str.cpp"],
                located,
                image_sections[b".text"],
                correct_fixups,
                metadata,
                vc6_rows,
            )
        dll_api.verify(
            build,
            module,
            data,
            definitions,
            located,
            image_sections,
            correct_fixups,
            check,
            metadata,
            api,
        )
        # The 2000 images and 2011 client supply ClassDef pointers in
        # registration code, independently of any virtual method search.
        info, methods = vtables.verify(
            build,
            module,
            objects,
            located,
            (f for i, f in pending if rows[i][6] == "multiple"),
            image_sections,
            definitions,
            exact,
            correct_fixups,
            registered,
            metadata.initializers,
            *vtable_writers,
        )
        for name, address in info.items():
            metadata.bind(name, address)
        for name, address in methods.items():
            metadata.bind(name, address, entry="virtual")
        if (build, module) == ("win-2011", "alice"):
            yield xinput.verify(
                located, definitions, image_sections, correct_fixups, metadata
            )
        yield from metadata.compare(
            located, calls, definitions, image_sections, correct_fixups
        )

    return located, image_sections, check, metadata, finish, excluded


def compare_renderer(library, objects, path):
    """Compare named code contributions before linking, including short ones."""
    by_stem = defaultdict(list)
    for unit, obj in objects:
        by_stem[Path(unit).stem].append((unit, obj))
    counts = Counter()
    resolved_counts = Counter()
    label_count = 0
    pairs = []
    differences = {}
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
            if not any(contributions(member, original)):
                continue
            [(unit, rebuilt)] = by_stem[Path(member).stem]
            if rebuilt:
                pairs.append((member, original, rebuilt))
            compiler = 0x00847809 if unit.endswith(".cpp") else 0x00837809
            before, _ = coff(original, compiler)
            after = coff(rebuilt, compiler)[0] if rebuilt else {}
            resolved = coff(original, compiler, resolve_labels=True)[0]
            candidate = (
                coff(rebuilt, compiler, resolve_labels=True)[0] if rebuilt else {}
            )
            for obj, bodies in [(original, before), (rebuilt, after)]:
                if obj and len(bodies) != sum(1 for _ in contributions(member, obj)):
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
                if checked == "bytes-differ" and name in renderer_blocks.SPANS:
                    if name in differences:
                        raise ValueError(f"ambiguous renderer difference {name}")
                    differences[name] = list(
                        renderer_blocks.audit(name, resolved[name], candidate[name])
                    )
                writer.writerow(
                    [member, name, len(blob), len(refs), result, local, checked]
                )
                counts[result] += 1
                label_count += local
                resolved_counts[checked] += 1
    renderer_debug.report(pairs, path.parent)
    with (path.parent / "renderer-blocks.tsv").open("x") as out:
        writer = csv.writer(out, delimiter="\t", lineterminator="\n")
        writer.writerow(
            ["symbol", "start", "stop", "operation", "changed_bytes", "refs"]
        )
        for name in sorted(differences):
            writer.writerows(differences[name])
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
    with ExitStack() as stack:

        def table(name):
            stream = stack.enter_context((args.out / (name + ".tsv")).open("w"))
            return csv.writer(stream, delimiter="\t", lineterminator="\n")

        api = table("dll-api")
        api.writerow(dll_api.HEADER)
        exports = table("string-exports")
        exports.writerow(string_exports.HEADER)
        runtime_rows = table("runtime")
        runtime_rows.writerow(runtime_links.HEADER)
        vc6_rows = table("vc6-runtime")
        vc6_rows.writerow(vc6_runtime.HEADER)
        import_rows = table("imports")
        import_rows.writerow(system_imports.HEADER)
        imports = None
        runtime = None
        if args.vc9:
            imports = system_imports.Imports(
                args.vc9 / "WinSDK/Lib", archive_members, import_rows
            )
            crt = verify(
                (args.vc9 / "VC/lib/libcmt.lib").read_bytes(),
                runtime_links.DIGEST,
                "VC9 i386 libcmt.lib",
            )
            runtime = runtime_links.Runtime(archive_members(crt))
        rejected = table("rejected")
        rejected.writerow(
            [
                "build",
                "module",
                "unit",
                "symbol",
                "absent_class",
                "address",
                "bytes",
                "alternatives",
            ]
        )
        layouts = table("layouts")
        layouts.writerow(
            ["build", "module", "symbol", "base", "starts", "operands", "offset_counts"]
        )
        additional = table("metadata")
        additional.writerow(confirmed.HEADER)
        vtable_writers = (
            table("vtables"),
            table("virtual-methods"),
            table("table-edges"),
        )
        vtable_writers[0].writerow(vtables.TABLE_HEADER)
        vtable_writers[1].writerow(vtables.METHOD_HEADER)
        vtable_writers[2].writerow(vtables.EDGE_HEADER)
        game_events = table("responses")
        game_events.writerow(EVENT_HEADER)
        classes = table("classes")
        classes.writerow(CLASS_HEADER)
        ledger = table("units")
        details = table("candidates")
        links = table("linked")
        issues = table("link-issues")
        strings = table("string-calls")
        events = table("player-events")
        callees = table("callees")
        callees.writerow(
            [
                "build",
                "module",
                "address",
                "bytes",
                "callers",
                "search",
                "unit",
                "symbol",
            ]
        )
        events.writerow(
            ["build", "slot", "event", "object", "method", "callback", "target"]
        )
        strings.writerow(["build", "module", "symbol", "address", "references"])
        links.writerow(
            [
                "build",
                "module",
                "evidence",
                "references",
                "contributions",
                "starts",
                "span_bytes",
                "cumulative_starts",
                "cumulative_bytes",
            ]
        )
        issues.writerow(
            [
                "build",
                "module",
                "evidence",
                "unit",
                "source",
                "address",
                "offset",
                "target",
                "observed",
                "expected",
                "referring_starts",
            ]
        )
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
            [
                "build",
                "module",
                "unit",
                "symbol",
                "bytes",
                "fixed",
                "result",
                "link_evidence",
                "call_target",
                "caller_starts",
                "callee_check",
            ]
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
                links,
                issues,
                strings,
                callees,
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
                    vc9_editor(stage)
                    vc9_input(stage)
                else:
                    vc6_compatibility(stage, args.vc9)
                    vc6_game_events(stage, demo=not args.disc)
                first, directory, subdir = next(item for item in targets if item[1])
                date = player_date(
                    stage, load(directory, first, subdir + "fgamex86.dll")
                )
                for mod in PROJECTS:
                    # Build both sides of the two demo-only callback layouts.
                    demo_objects = None
                    if not vc9 and args.demo and (mod != "fgamex86" or not args.disc):
                        with demo_interfaces(stage):
                            demo_objects = compile_project(args, stage, mod, False)
                    objects = (
                        demo_objects
                        if demo_objects and (mod == "alice" or not args.disc)
                        else compile_project(args, stage, mod, vc9)
                    )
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
                        if build == "demo-2000" and demo_objects:
                            objects = demo_objects
                        if build == "demo-2000" and mod == "alice":
                            compare_aliases(data, dict(objects)["alias.c"])
                        # Three response tables and one API initializer differ
                        # when comparing both 2000 editions in a single run.
                        if build == "demo-2000" and mod == "fgamex86" and args.disc:
                            vc6_game_events(stage, demo=True)
                            player_date(stage, data, date)
                            replacements = {}
                            with demo_interfaces(stage):
                                for unit in ("actor", "player", "weapon", "g_main"):
                                    (replacement,) = compile_project(
                                        args, stage, mod, False, unit=unit
                                    )
                                    replacements[replacement[0]] = replacement
                            objects = [
                                replacements.get(name, (name, obj))
                                for name, obj in objects
                            ]
                        result = scan(
                            build,
                            mod,
                            data,
                            objects,
                            ledger,
                            details,
                            links,
                            issues,
                            strings,
                            callees,
                        )
                        if result is None:
                            continue
                        located, regions, check, metadata, finish, excluded = result
                        if mod in LAYOUTS:
                            for row in layout_rows(located, regions, LAYOUTS[mod]):
                                layouts.writerow([build, mod, *row])
                        registered = verify_classes(
                            build,
                            mod,
                            objects,
                            located,
                            regions,
                            data,
                            classes,
                            check,
                            metadata,
                        )
                        for (unit, name), row in sorted(excluded.items()):
                            rejected.writerow([build, mod, unit, name, *row])
                        verify_events(
                            build,
                            mod,
                            stage / "src",
                            objects,
                            located,
                            regions,
                            data,
                            registered,
                            game_events,
                            check,
                            metadata,
                        )
                        for row in finish(
                            registered,
                            vtable_writers,
                            api,
                            exports,
                            runtime,
                            runtime_rows,
                            vc6_rows,
                            imports,
                        ):
                            additional.writerow([build, mod, *row])
                        if mod == "fgamex86":
                            verify_player_events(
                                build,
                                dict(objects)["player.cpp"],
                                located,
                                regions,
                                declarations(stage / "src/fgame"),
                                events,
                            )

    confirmed.coverage(args.out)


if __name__ == "__main__":
    main()
