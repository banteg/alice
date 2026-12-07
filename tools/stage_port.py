"""Reproduce a native working tree from the pinned, unmodified reconstruction."""

import argparse
import tempfile
from pathlib import Path

from survey import ROOT, loading_headers, project, stage_sources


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


def adapt(path, s):
    if path == "fgame/q_math.c":
        s = region(
            s,
            "__declspec( naked ) int BoxOnPlaneSide",
            "#pragma warning( default: 4035 )",
            "",
        )
        s = region(s, "static const float ONE_HALF", "float Q_fabs", "")
    if path == "qcommon/q_shared.h":
        s = replace(s, '#define\tCPUSTRING\t"win-x86"', '#define CPUSTRING "native"')
        s = replace(s, r"#define" + "\t" + r"PATH_SEP '\\'", "#define PATH_SEP '/'")
    if path == "fgame/g_main.cpp":
        s = replace(
            s,
            'extern "C" game_export_t *GetGameAPI',
            'extern "C" ALICE_EXPORT game_export_t *GetGameAPI',
        )
    if path == "cgame/cg_main.c":
        s = replace(
            s,
            "clientGameExport_t *GetCGameAPI(",
            "ALICE_EXPORT clientGameExport_t *GetCGameAPI(",
        )
    if path in ("fgame/g_utils.cpp", "fgame/g_utils.h"):
        s = replace(
            s,
            "G_Trace( Vector &start, Vector &mins, Vector &maxs, Vector &end,",
            "G_Trace( Vector start, Vector mins, Vector maxs, Vector end,",
        )
    if path == "fgame/g_phys.cpp":
        s = replace(
            s,
            "Vector &in, Vector &normal, Vector &out",
            "Vector &in, Vector normal, Vector &out",
            2,
        )
    if path in ("fgame/worldspawn.h", "fgame/worldspawn.cpp"):
        for method in ["GetTargetList", "GetNextEntity"]:
            s = replace(s, method + "( str &targetname", method + "( str targetname")
    if path == "fgame/weaputils.cpp":
        s = replace(
            s, "(Vector &)( bounce_start + real_dir )", "( bounce_start + real_dir )"
        )
    if path == "fgame/dialog.cpp":
        s = replace(
            s,
            'ForceState( "KILLED_FALLING", NULL )',
            'ForceState( "KILLED_FALLING", "" )',
        )
    if path in ("fgame/globalcmd.cpp", "fgame/player_util.cpp"):
        s = replace(
            s, "PostEvent( Event( EV_Remove ), 0 )", "PostEvent( EV_Remove, 0 )", 2
        )
    if path == "fgame/globalcmd.cpp":
        s = replace(s, "__debugbreak();", 'gi.DPrintf("script breakpoint\\n");')
    if path == "common/listener.h":
        s = replace(s, "AddVector( Vector &vec )", "AddVector( Vector vec )", 2)
        s = replace(
            s,
            "void L_ClearEventList( void );",
            "void L_ClearEventList( void );\n#ifdef GAME_DLL\nvoid L_ProcessPendingEvents();\nvoid L_InitEvents();\n#endif",
        )
    if path == "common/listener.cpp":
        s = replace(s, "::delete[] ( (void *)event );", "::delete[] ( (char *)event );")
    if path == "common/class.cpp":
        # A four-byte prefix misaligns native C++ objects, including vtables.
        s = replace(s, "s += sizeof( int );", "s += 16;")
        s = replace(s, "return p + 1;", "return p + 4;")
        s = replace(s, "p = ( (int *)ptr ) - 1;", "p = ( (int *)ptr ) - 4;")
    return s


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--source", type=Path, default=ROOT / ".local/upstream")
    p.add_argument("--remaster", type=Path, default=ROOT / ".local/refs/win-2011")
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        stage_sources(args.source, stage, True)
        loading_headers(args.source, stage, args.remaster)
        for path in (stage / "src").rglob("*"):
            if not path.is_file() or path.suffix.lower() not in (
                ".c",
                ".cpp",
                ".h",
                ".inl",
            ):
                continue
            rel = path.relative_to(stage / "src").as_posix()
            text = path.read_bytes().decode("latin1").replace("\r\n", "\n")
            write(args.out / rel, adapt(rel, text).encode("latin1"))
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
                if not (args.out / rel).exists():
                    raise ValueError(rel)
                cmake.append('  "${src}/' + rel + '"')
            cmake.append(")")
        write(args.out / "projects.cmake", ("\n".join(cmake) + "\n").encode())


if __name__ == "__main__":
    main()
