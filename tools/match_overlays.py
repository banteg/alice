"""Source-only adjustments for object comparisons. Never applied to the port."""

import csv
import re
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from probe_pmove import ROOT, u32, verify
from renderer_source import restore as restore_renderer


def change(root, path, old, new, count=1):
    file = root / path
    data = file.read_bytes()
    if data.count(old) != count:
        raise ValueError(f"Unexpected anchor count in {file}")
    file.write_bytes(data.replace(old, new))


def game_date(dll):
    """Infer the compilation day from the COFF link timestamp alone."""
    pe = u32(dll, 60)
    if dll[pe : pe + 4] != b"PE\0\0":
        raise ValueError("Missing PE header")
    # A fixed offset reproduces all three dates without depending on host
    # time zone, locale or current time. It cannot tell us where cl ran.
    day = datetime.fromtimestamp(u32(dll, pe + 8), timezone(timedelta(hours=-6)))
    month = [
        "Jan",
        "Feb",
        "Mar",
        "Apr",
        "May",
        "Jun",
        "Jul",
        "Aug",
        "Sep",
        "Oct",
        "Nov",
        "Dec",
    ][day.month - 1]
    return f'"{month} {day.day:2d} {day.year}"'.encode("ascii")


def player_date(stage, dll, previous=b"__DATE__"):
    date = game_date(dll)
    change(
        stage / "src",
        "fgame/player.cpp",
        b"GAMEVERSION, " + previous + b" );",
        b"GAMEVERSION, " + date + b" );",
    )
    return date


def constructors(root):
    # VC6 rejects explicit instantiation of constructors and destructors.
    # Whole-class instantiation would also request unsupported operators on
    # EventVar and EventArgDef. Specialize only the requested functions using
    # the original bodies, retaining the surrounding project conditionals.
    header = (root / "common/container.h").read_bytes()
    path = root / "common/container.cpp"

    def specialize(match):
        name, method = match.groups()
        body = header.split(b"Container<Type>::" + method + b"() ", 1)[1]
        body = body[: body.index(b"}") + 1]
        if body.count(b"{") != 1 or b"FreeObjectList();" not in body:
            raise ValueError("Changed Container constructor or destructor")
        return b"template <> " + name + b"::" + method + b"() " + body

    updated, count = re.subn(
        rb"^template (Container<.+?>)::(~?Container)\(\);$",
        specialize,
        path.read_bytes(),
        flags=re.MULTILINE,
    )
    if count != 56:
        raise ValueError(f"Expected 56 Container specializations, got {count}")
    path.write_bytes(updated)


def vc6_string_calls(root):
    # VC6 /FAcs listings map individual call offsets to the pinned source
    # lines. Even a single shader parser uses both comparison families.
    # Several calls share one line, so check both totals after substitution.
    totals = [0, 0]
    with (ROOT / "decomp/vc6-string-calls.tsv").open() as table:
        for row in csv.DictReader(table, delimiter="\t"):
            path = root / row["file"]
            lines = path.read_bytes().splitlines(keepends=True)
            for i, function in enumerate(("_stricmp", "_strnicmp")):
                if row[function] == "-":
                    continue
                old = (b"Q_stricmp(", b"Q_stricmpn(")[i]
                new = function.encode() + b"("
                for num in row[function].split(","):
                    index = int(num) - 1
                    if old not in lines[index]:
                        raise ValueError(f"Expected {old!r} at {path}:{num}")
                    totals[i] += lines[index].count(old)
                    lines[index] = lines[index].replace(old, new)
            path.write_bytes(b"".join(lines))
    if totals != [175, 6]:
        raise ValueError(f"Unexpected CRT string comparison counts {totals}")


def vc6_string_exports(root):
    """Restore the 2000 str interface in the temporary VC6 tree only."""
    header, implementation = "common/str.h", "common/str.cpp"
    # Let the owning translation unit emit the out-of-line exports once.
    # Forcing a copy of every method in every caller changes VC6 inlining.
    change(
        root,
        header,
        b"class str {",
        b"#ifdef BUILD_STR\nclass __declspec(dllexport) str {\n#else\nclass str {\n#endif",
    )
    for previous, declaration in (
        (b"str( const int num );", b"str( const unsigned num );"),
        (b"str &operator+=( const int a );", b"str &operator+=( const bool a );"),
        (
            b"int cmpn( const char *text, int n ) const;",
            b"int cmpn( const str &text, int n ) const;",
        ),
        (
            b"int icmpn( const char *text, int n ) const;",
            b"int icmpn( const str &text, int n ) const;",
        ),
    ):
        change(root, header, previous, previous + b"\n\t" + declaration)

    # All five exported assignment bodies dereference both operands
    # unconditionally. Retain the new reference before releasing the old.
    path = root / header
    src = path.read_bytes()
    a = src.index(b"inline void str::operator=( const str &text ) {")
    b = src.index(b"\n}", a)
    path.write_bytes(
        src[:a]
        + b"""inline void str::operator=( const str &text ) {
	text.m_data->AddRef();
	m_data->DelRef();
	m_data = text.m_data;"""
        + src[b:]
    )

    # The exported unsigned constructor, like the signed one, also puts
    # its format literal into the compiler's export directives.
    a = src.index(b"inline str::str( const int num )")
    b = src.index(b"\n}", a) + 2
    ctor = src[a:b].replace(b"int num", b"unsigned num").replace(b"%d", b"%u")
    path = root / implementation
    src = path.read_bytes()
    a = src.index(b"static const int STR_ALLOC_GRAN")
    path.write_bytes(
        b"#define BUILD_STR\n"
        + src[:a]
        + ctor
        + b"\n\n"
        + src[a:]
        + b"""
str &str::operator+=( const bool a ) {
	append( a ? "true" : "false" );
	return *this;
}

int str::cmpn( const str &text, int n ) const {
	return str::cmpn( c_str(), text.c_str(), n );
}

int str::icmpn( const str &text, int n ) const {
	return str::icmpn( m_data->data, text.m_data->data, n );
}
"""
    )


def vc6_classes(root):
    # The bubbles vtable points straight to Entity::Think on both 2000
    # DLLs. The original Mac table names that same inherited method.
    change(root, "fgame/bubbles.cpp", b"\tvirtual void Think( void );\n", b"")
    bubbles = root / "fgame/bubbles.cpp"
    source, removed = re.subn(
        rb"^void bubbles::Think\( void \) \{\n(?s:.*?)^}\n",
        b"",
        bubbles.read_bytes(),
        flags=re.MULTILINE,
    )
    if removed != 1:
        raise ValueError("Expected the 2011 bubbles::Think override")
    bubbles.write_bytes(source)
    # The earlier SDK has no exception specification on Class::operator
    # new. VC6 then restores its unwind state between allocations in the
    # inlined window constructors, as in the original demo.
    for ext, count in (("h", 1), ("cpp", 2)):
        change(
            root,
            "common/class." + ext,
            b"operator new( size_t s ) throw()",
            b"operator new( size_t s )",
            count,
        )
    # Register Class before its constructor so the factory includes
    # exception cleanup. The original factories in all five 2000 images
    # use the 96-byte form and call a separate constructor.
    registration = b"CLASS_DECLARATION( NULL, Class, NULL ) {\n\t{ NULL, NULL }\n};"
    change(root, "common/class.cpp", registration, b"")
    change(
        root,
        "common/class.cpp",
        b"Class::Class() {",
        registration + b"\n\nClass::Class() {",
    )
    # The original factories for these types initialize members in place.
    for path, name in (
        ("common/uilistbase.cpp", b"UIListBox"),
        ("fgame/PlayerStart.cpp", b"PlayerStart"),
        ("fgame/behavior.cpp", b"TorsoTurn"),
        ("fgame/gamescript.cpp", b"ScriptLibrarian"),
    ):
        ctor = name + b"::" + name + b"() {"
        change(root, path, ctor, b"inline " + ctor)
    change(
        root,
        "fgame/program.h",
        b" {\n\t\ttype = t;\n\t\tdef = d;\n\t\tnext = n;\n\t\taux_type = aux;\n\t}",
        b" : type(t), def(d), next(n), aux_type(aux) {}",
    )
    # Both 2000 Player display methods end at the same empty method as
    # two independently located calls. The event handler calls it and
    # returns with stack cleanup. The virtual override tail-calls it.
    change(
        root,
        "fgame/player.cpp",
        b"\tEntity::showModel();\n",
        b"\tEntity::showModel();\n\tUpdateWeapons();\n",
        2,
    )
    # Both 2000 DLLs allocate 604 bytes for Chase. The later, unsaved
    # path_failed flag also shifts nine behaviors that contain a Chase.
    change(root, "fgame/steering.h", b"\tqboolean path_failed;\n", b"")
    for value in (b"qtrue", b"qfalse"):
        change(root, "fgame/steering.cpp", b"path_failed = " + value + b";", b"")
    change(
        root,
        "fgame/behavior.cpp",
        b'\t\tif ( chase.path_failed && !self.model.cmp( "models/alice.tik" ) && movegoal ) {\n'
        b"\t\t\tself.setOrigin( movegoal->origin );\n\t\t}\n",
        b"",
    )
    # The original factory constructs Aim in place. Without inlining, the
    # masked search finds the unrelated CameraManager factory instead.
    change(root, "fgame/behavior.cpp", b"Aim::Aim() {\n}", b"inline Aim::Aim() {\n}")
    # With the global before Init, VC6 emits an 80-byte constructor with
    # exception handling. That pattern actually belongs to MapCell. Let VC6
    # see the body of Init first, as in the 32-byte original constructor.
    change(root, "fgame/game.cpp", b"Game game;\n", b"")
    with (root / "fgame/game.cpp").open("ab") as file:
        file.write(b"\nGame game;\n")
    # useinvitem dispatches through slot 0x10c for each 2000 subclass.
    for blank, count in ((b" ", 4), (b" " * 9, 1)):
        change(
            root,
            "fgame/inventoryitem.cpp",
            b"\tvoid" + blank + b"Use( Event *ev );",
            b"\tvirtual void Use( Event *ev );",
            count,
        )


def demo_ui(root):
    # In the demo, UIWidget and UILabel register as 464 and 480 bytes.
    # The highlighttextwidget and dropshadow responses, and the separate
    # highlight material, only appear in the 2011 image.
    def omit(file, pattern, count=1):
        path = root / "common" / file
        updated, n = re.subn(pattern, b"", path.read_bytes(), flags=re.MULTILINE)
        if n != count:
            raise ValueError(f"Expected {count} matches for {pattern!r} in {file}")
        path.write_bytes(updated)

    omit(
        "uiwidget.h",
        rb"^\t.*(?:m_highlightTextWidget|LayoutHighlightTextWidget).*\n",
        2,
    )
    omit("uiwidget.cpp", rb"^.*EV_Widget_HighlightTextWidget.*\n", 2)
    omit(
        "uiwidget.cpp",
        rb"^void UIWidget::LayoutHighlightTextWidget\([^\n]+\n(?s:.*?)^}\n",
    )
    omit("uiwindowmanager.h", rb"^extern UIReggedMaterial \*highlight_material;\n")
    omit("uicheckbox.cpp", rb"^UIReggedMaterial \*highlight_material;\n")
    # The demo shares UIWidget::KeyEvent even in the checkbox table.
    # The Mac class has no separate KeyEvent either. Keep the 2011
    # override for keyboard and gamepad activation in the native port.
    omit("uicheckbox.h", rb"^\tvirtual int  KeyEvent\( int key, int time \);\n")
    omit("uicheckbox.cpp", rb"^int UICheckBox::KeyEvent\([^\n]+\n(?s:.*?)^}\n")
    for file, name in (
        ("uicheckbox.cpp", b"text"),
        ("uislider.cpp", b"text"),
        ("uilist.cpp", b"widget"),
    ):
        omit(file, rb"^\tUIWidget \*" + name + rb";\n")
        omit(
            file,
            rb"^\t"
            + name
            + rb" = uWinMan.FindWidget\( m_highlightTextWidget \);\n(?s:.*?)^\t}\n",
        )
        if file != "uilist.cpp":
            omit(file, rb"^\tif \( .*highlight_material.* \) {\n[^\n]*\n\t}\n", 2)

    omit("uilabel.h", rb"^\t.*(?:m_shadow|SetDropShadow).*\n", 2)
    omit("uilabel.cpp", rb"^.*EV_UILabel_DropShadow.*\n", 2)
    omit("uilabel.cpp", rb"^\tm_shadow = 0;\n")
    omit("uilabel.cpp", rb"^void UILabel::SetDropShadow\([^\n]+\n[^\n]*\n}\n")
    omit("uilabel.cpp", rb"^\t\tif \( m_shadow \) {\n(?s:.*?)^\t\t}\n")

    # Both registered factories call UIWidget directly and allocate the
    # window buttons in place. A separate UIFloatingWindow constructor
    # gives the factory a spurious match with UIFakkLabel instead.
    file = "common/uifloatingwindow.cpp"
    data = (root / file).read_bytes()
    start = data.index(b"UIFloatingWindow::UIFloatingWindow()")
    ctor = data[start : data.index(b"\n}", start) + 2]
    change(root, file, ctor, b"")
    # Using the existing inline setter on the three child widgets keeps
    # EAX for each store in the larger UINotepad factory. The direct
    # assignments leave two different register choices in that caller.
    if ctor.count(b"->m_noRescale = true;") != 3:
        raise ValueError("Unexpected number of floating window children")
    ctor = ctor.replace(b"->m_noRescale = true;", b"->setNoRescale( true );")
    header = "common/uifloatingwindow.h"
    change(
        root,
        header,
        b'#include "uiwidget.h"',
        b'#include "uiwidget.h"\n#include "uibutton.h"',
    )
    change(root, header, b"\tUIFloatingWindow();", b"\t" + ctor.split(b"::", 1)[1])
    # Use the store order in the demo's 784-byte widget constructor.
    # Its table shares slot zero with four derived widgets.
    change(
        root,
        "common/uiwidget3d.cpp",
        b"\tm_posX = 0;\n\tm_posY = 0;\n\tm_width = 64.0f;\n\tm_playerStat = -1;",
        b"\tm_playerStat = -1;\n\tm_posX = 0;\n\tm_posY = 0;\n\tm_width = 64.0f;",
    )
    change(
        root,
        "common/uiwidget3d.cpp",
        b"\tm_animTime = 0;\n\tm_animFrame = 0;\n\tm_startFrame = 0;\n\tm_numFrames = 1;",
        b"\tm_startFrame = 0;\n\tm_numFrames = 1;\n\tm_animTime = 0;\n\tm_animFrame = 0;",
    )
    change(
        root,
        "common/uinotepad.cpp",
        b"UINotepad::UINotepad()",
        b"inline UINotepad::UINotepad()",
    )
    # The overloaded event receiver starts a VC6 runtime initializer at
    # response offset 36. Keep the filename overload's boolean result.
    change(
        root,
        "common/uinotepad.h",
        b"bool         OpenFile( Event *ev );",
        b"void         OpenFile( Event *ev );",
    )
    change(
        root,
        "common/uinotepad.cpp",
        b"bool UINotepad::OpenFile( Event *ev ) {\n\treturn OpenFile(",
        b"void UINotepad::OpenFile( Event *ev ) {\n\tOpenFile(",
    )
    change(
        root,
        "common/uinotepad.cpp",
        b"( void ( UINotepad::* )( Event * ) )( bool ( UINotepad::* )( Event * ) )&UINotepad::OpenFile",
        b"&UINotepad::OpenFile",
    )


def vc6_layouts(root):
    # The two download path buffers in clc shrink by 264 bytes in total.
    # The one server name in cls shrinks by 132. The vertex arrays in tess
    # begin at 24, 40, 56, ... bytes per vertex, all with the same count.
    change(root, "qcommon/q_shared.h", b"MAX_OSPATH\t\t\t260", b"MAX_OSPATH\t\t\t128")
    change(
        root,
        "qcommon/qfiles.h",
        b"SHADER_MAX_VERTEXES\t30000",
        b"SHADER_MAX_VERTEXES\t3000",
    )
    change(root, "cgame/tr_types.h", b"\tint                  wideScreen;\n", b"")
    change(
        root,
        "renderer/tr_draw.c",
        b"glConfig.wideScreen ? glConfig.vidWidth / 640.0 * 0.75 : ",
        b"",
    )
    change(
        root,
        "renderer/tr_public.h",
        b"\tvoid\t(*SetFull2DWindow)( qboolean bEnable );\n",
        b"",
    )
    change(
        root, "renderer/tr_init.c", b"\tre.SetFull2DWindow = SetFull2DWindow;\n", b""
    )
    for file, count in (("qcommon/cl_ui.cpp", 3), ("qcommon/cl_uiview3d.cpp", 2)):
        for value in (b"qtrue", b"qfalse"):
            change(root, file, b"re.SetFull2DWindow( " + value + b" );", b"", count)

    # Runtime values precede the 2000 UI callbacks. The later widescreen
    # field and the extra lookup at the end of the export group are absent.
    ui = "common/uiwidget3d.h"
    change(root, ui, b"\tint      wideScreen;\n", b"")
    change(root, ui, b"\tint ( *GetZoneForLocalName )( const char *name );\n", b"")
    path = root / ui
    src = path.read_bytes()
    a = src.index(b"\tconst char *( *GetMapTitle )")
    b = src.index(b"\tint      realtime;", a)
    c = src.index(b"} uiimport_t;", b)
    path.write_bytes(src[:a] + src[b:c] + src[a:b] + src[c:])
    ui = "qcommon/cl_ui.cpp"
    for line in (
        b"wideScreen = cls.glconfig.wideScreen",
        b"GetMapTitle = UI_GetMapLongName",
        b"GetZoneForLocalName = UI_GetZoneForLocalName",
    ):
        change(root, ui, b"\tuii." + line + b";\n", b"")
    path = root / ui
    src = path.read_bytes()
    a = src.index(b"\tif ( uii.wideScreen ) {")
    b = src.index(b"\t} else {\n", a) + len(b"\t} else {\n")
    c = src.index(b"\t}\n", b)
    path.write_bytes(src[:a] + src[b + 1 : c] + src[c + 3 :])


def reordered(src, start, end, order):
    a = src.index(start)
    b = src.index(end, a)
    fields = src[a:b].splitlines()
    if sorted(order) != list(range(len(fields))):
        raise ValueError("Unexpected callback layout")
    return src[:a] + b"\n".join(fields[i] for i in order) + src[b:]


@contextmanager
def demo_interfaces(stage):
    # The disc retained the 2011 order. The demo exchanges eleven scene
    # callbacks with seven drawing and query callbacks, preserving each group.
    path = stage / "src/cgame/cg_public.h"
    src = path.read_bytes()
    a = src.index(b"\tvoid ( *R_ClearScene )")
    b = src.index(b"\tvoid ( *R_SetColor )", a)
    c = src.index(b"\t// =========== Swipes", b)
    if src[a:b].count(b"( *R_") != 11 or src[b:c].count(b"( *R_") != 7:
        raise ValueError("Unexpected client renderer callbacks")
    # Slot offsets relative to the returned pointers in the demo DLLs.
    client = reordered(
        src[:a] + src[b:c] + src[a:b] + src[c:],
        b"\tvoid ( *CG_Init )",
        b"\n\n} clientGameExport_t;",
        (1, 2, 0, 3, 6, 4, 5),
    )
    game = stage / "src/fgame/g_public.h"
    original = game.read_bytes()
    server = reordered(
        original,
        b"\tvoid ( *ClientBegin )",
        b"\n\n\tvoid ( *BotBegin )",
        (1, 2, 0, 4, 3),
    )
    try:
        path.write_bytes(client)
        game.write_bytes(server)
        yield
    finally:
        path.write_bytes(src)
        game.write_bytes(original)


def vc6_dll_api(root):
    path = root / "cgame/cg_main.c"
    src = path.read_bytes()
    a = src.index(b"void CG_Init( clientGameImport_t *imported,")
    b = src.index(b"\n}", a) + 1
    update = b"\tcgi.UpdateLoadingScreen();\n"
    if src[a:b].count(update) != 4:
        raise ValueError("Unexpected CG_Init loading calls")
    path.write_bytes(src[:a] + src[a:b].replace(update, b"") + src[b:])

    # The two game callbacks go directly from L_InitEvents to Viewmodel
    # setup and from closing the player log to level cleanup respectively.
    change(root, "fgame/g_main.cpp", b"\t\tSwap_Init();\n", b"")
    for message in (b"*resetdialog", b"*cleartext"):
        change(
            root,
            "fgame/g_main.cpp",
            b'\t\tgi.WidgetPrintf( "aliceDialog", "' + message + b'" );\n',
            b"",
        )

    # The 2000 game copies 111 dwords. Slot 110 takes two arguments and
    # executes the locationprint command. The later loading callback at
    # that index (and its sixty game-side calls) is absent here.
    change(root, "fgame/g_public.h", b"\tvoid ( *UpdateLoadingScreen )( void );\n", b"")
    change(
        root,
        "qcommon/sv_game.c",
        b"\timport.UpdateLoadingScreen = CL_UpdateLoadingScreen;\n",
        b"",
    )
    for unit, count in (
        ("archive", 6),
        ("compiler", 1),
        ("g_main", 21),
        ("g_spawn", 9),
        ("level", 15),
        ("program", 8),
    ):
        change(root, f"fgame/{unit}.cpp", b"gi.UpdateLoadingScreen();", b"", count)


def vc6_compatibility(stage, sdk):
    root = stage / "src"
    vc6_string_calls(root)
    vc6_string_exports(root)
    constructors(root)
    vc6_classes(root)
    demo_aliases(root)
    demo_engine(root)
    demo_ui(root)
    vc6_layouts(root)
    vc6_dll_api(root)
    change(
        root,
        "common/uiwidget3d.h",
        b"int hmodel, vec3_t origin,",
        b"int hmodel, float *const origin,",
    )
    change(
        root,
        "renderer/tr_sun_flare.cpp",
        b"static const int max_flares = 20;",
        b"enum { max_flares = 20 };",
    )
    change(root, "renderer/tr_sun_flare.cpp", b"const int lens_flare::max_flares;", b"")
    change(root, "fgame/globalcmd.cpp", b"__debugbreak();", b"__asm int 3")
    # For VC6 a loop variable is still in scope beyond the first loop.
    for bound in (b"surf->numVerts", b"surf->numVerts * surf->numFrames"):
        change(
            root,
            "qcommon/tiki_main.cpp",
            b"for ( int j = 0; j < " + bound + b";",
            b"for ( j = 0; j < " + bound + b";",
        )
    for path, definitions in (
        ("qcommon/common.c", b"#define CSIDL_FLAG_CREATE 0x8000\n"),
        ("win32/win_wndproc.c", b"#define VK_XBUTTON1 5\n#define VK_XBUTTON2 6\n"),
    ):
        file = root / path
        file.write_bytes(definitions + file.read_bytes())
    if sdk:
        # The legacy compiler's headers predate XInput. Add only that one
        # declaration header, keeping all other Win32 types from VC6.
        source = sdk / "WinSDK/Include/Xinput.h"
        (root / "win32/xinput.h").write_bytes(
            verify(
                source.read_bytes(),
                "b80d9017fbe64703b986c37678a767d19c11e3bcffd89b5c297bafd922c01519",
                source.name,
            )
        )
        change(
            root, "win32/win_input.c", b"#include <xinput.h>", b'#include "xinput.h"'
        )


def demo_aliases(root):
    # Unlike the remaster, the demo counted up to 64 matching names and
    # recorded their pointers in a scratch array during both prefix scans.
    path = "qcommon/alias.c"
    change(root, path, b"/ 32768.0;", b"/ 32768.0f;")
    change(root, path, b"weight > random_weight", b"random_weight < weight")
    change(root, path, b"numfound = 0;", b"numfound;")
    change(root, path, b"totalweight = 0;", b"numfound = 0;\n\ttotalweight = 0;")
    change(
        root,
        path,
        b"void Alias_ListFindRandomRange(",
        b"AliasListNode_t *found[64];\nvoid Alias_ListFindRandomRange(",
    )
    change(
        root,
        path,
        b"if ( ( *ptr )->alias_name[len] != '_' ) {",
        b"if ( numfound < 64 && ( *ptr )->alias_name[len] != '_' ) {\n"
        b"\t\t\tfound[numfound++] = *ptr;",
        2,
    )


def vc6_player_events(stage, demo):
    """Arrange whole event/handler pairs in the order used by each 2000 DLL."""
    path = stage / "src/fgame/player.cpp"
    source = path.read_bytes()
    anchor = b"\t{ &EV_Player_KnifeAttack, &Player::KnifeAttackEvent },\n"
    start = source.index(anchor) + len(anchor)
    end = source.index(b"\t{ &EV_Player_CheshireCatHelp,", start)
    entries = source[start:end].splitlines(keepends=True)
    indexed = {
        line.split(b"&EV_Player_")[1].split(b",")[0].decode(): line for line in entries
    }
    disc = [
        "IceWandAttack",
        "JacksAttack",
        "ClearThermal",
        "ClearCatMessage",
        "ChessPuzzle",
        "BossLevel",
        "KillAllDemons",
        "DeadTime",
        "SetLastFiredTime",
        "DeadTimeWatch",
        "JacksSecondaryAttack",
        "MalletAttack",
        "EyestaffBeamStop",
        "EyestaffSkyAttack",
        "EyestaffSkyStop",
        "InQueen2",
        "SwimsInWater",
        "HasMockTurtleShell",
        "RestoreWeapon",
        "Stealth",
        "StealthToggle",
    ]
    if len(entries) != len(disc) or set(indexed) != set(disc):
        raise ValueError("Unexpected player response block")
    order = (
        [
            "ClearThermal",
            "ClearCatMessage",
            "ChessPuzzle",
            "DeadTime",
            "SetLastFiredTime",
            "BossLevel",
            "MalletAttack",
            "SwimsInWater",
            "HasMockTurtleShell",
            "RestoreWeapon",
        ]
        if demo
        else disc
    )
    path.write_bytes(
        source[:start] + b"".join(indexed[key] for key in order) + source[end:]
    )


def vc6_game_events(stage, demo):
    """The 2000 editions also have different Actor and Weapon tables."""
    vc6_player_events(stage, demo)
    root = stage / "src/fgame"
    watch = b"\t{ &EV_Weapon_DeadTimeWatch, &Weapon::DeadTimeWatch },\n"
    change(root, "weapon.cpp", watch, b"")
    if demo:
        for suffix in (b"Attack", b"Stop", b"Update"):
            event = b"Eyebeam" + suffix
            change(
                root,
                "actor.cpp",
                b"\t{ &EV_Actor_" + event + b", &Actor::" + event + b" },\n",
                b"",
            )
    else:
        thrown = b"\t{ &EV_Weapon_ThrownWeapon, &Weapon::SetThrownWeapon },\n"
        change(root, "weapon.cpp", thrown, watch + thrown)


def demo_engine(root):
    # These anchors are exclusive to the 2000 engine. Only the demo has an
    # accessible reference for these functions. Leave VC9 and the port alone.
    change(root, "qcommon/q_shared.h", b'BASEGAME\t\t\t"base"', b'BASEGAME\t\t\t"demo"')
    change(root, "qcommon/cl_main.c", b'"sound/music/intro"', b'"music/intro"', 2)
    # All three calls in CL_MapLoading go straight to SCR_UpdateScreen.
    # Keep the throttled CL_UpdateLoadingScreen at the other call sites.
    path = root / "qcommon/cl_main.c"
    src = path.read_bytes()
    a = src.index(b"void CL_MapLoading(")
    b = src.index(b"\n}\n", a)
    if src[a:b].count(b"CL_UpdateLoadingScreen();") != 3:
        raise ValueError("Unexpected loading screen calls")
    path.write_bytes(
        src[:a]
        + src[a:b].replace(b"CL_UpdateLoadingScreen();", b"SCR_UpdateScreen();")
        + src[b:]
    )
    change(
        root, "win32/win_input.c", b'"joy_threshold", "0.2"', b'"joy_threshold", "0.15"'
    )
    # The two journal diagnostics call the independently located Com_DPrintf.
    # The cache hit in the same function still calls Com_Printf.
    for msg in (b"Loading %s from journal file.", b"Writing %s to journal file."):
        change(root, "qcommon/files.c", b'Com_Printf( "' + msg, b'Com_DPrintf( "' + msg)
    # These two go to the CRT routine that formats directly to _iob[1].
    change(
        root,
        "qcommon/cl_main.c",
        b'Com_Printf( "recursive shutdown',
        b'printf( "recursive shutdown',
    )
    change(root, "qcommon/cm_polylib.c", b'Com_Printf ("(%5.1f,', b'printf ("(%5.1f,')


def vc9_input(stage):
    # Preserve the original right-stick components through normalization.
    # The dead zone comes out of the clamped magnitude in place.
    root, path = stage / "src", "win32/win_input.c"
    change(root, path, b"float        scale;", b"float        nx, ny;")
    change(
        root,
        path,
        b"fy /= len;\n\t\t\tfx /= len;",
        b"nx = fx / len;\n\t\t\tny = fy / len;",
    )
    change(
        root,
        path,
        b"scale = len - XINPUT_GAMEPAD_RIGHT_THUMB_DEADZONE;",
        b"len -= XINPUT_GAMEPAD_RIGHT_THUMB_DEADZONE;",
    )
    change(root, path, b"( fx * scale )", b"( nx * len )")
    change(root, path, b"( -scale * fy )", b"( -ny * len )")


def vc9_editor(stage):
    # The VC9 allocation of registers around the two width measurements
    # depends on these expressions remaining at their points of use.
    root, path = stage / "src", "common/uimultilineedit.cpp"
    for name in (b"w", b"restlen"):
        change(root, path, b"\tint                   " + name + b";\n", b"")
    change(
        root,
        path,
        b"\t\t\t\t\t\trestlen = second->column - first->column;\n",
        b"",
    )
    change(
        root,
        path,
        b"getWidth( &text[first->column], restlen )",
        b"getWidth( &text[first->column], second->column - first->column )",
    )
    change(root, path, b"\t\t\t\t\t\tw = x2 - x;\n", b"")
    change(root, path, b"if ( w != 0 )", b"if ( ( x2 - x ) != 0 )")
    change(root, path, b"DrawBox( x, y, w,", b"DrawBox( x, y, x2 - x,")


def renderer_source(stage):
    restore_renderer(stage / "src/renderer")
