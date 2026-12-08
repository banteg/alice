"""Reproduce a native working tree from the pinned, unmodified reconstruction."""

import argparse
import re
import tempfile
from pathlib import Path

from audio_policy import policy
from render_fixes import renderer
from survey import ROOT, project, stage_sources
from widescreen import widescreen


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
    # Redirect only recovered CRT call sites, leaving system headers and
    # the independent Q_rand(seed) generator alone.
    s = re.sub(r"\bsrand(?=\s*\()", "AliceSeed", s)
    s = re.sub(r"\brand(?=\s*\()", "AliceRandom", s)
    s = re.sub(r"\bRAND_MAX\b", "ALICE_RAND_MAX", s)
    if path == "common/vector.h":
        # Retail scripts can supply blank or partial strings. sscanf leaves
        # the remaining fields untouched, so initialize all three first.
        s = region(
            s,
            "inline Vector::Vector( const char *text ) {",
            "inline Vector::operator float *( void )",
            """inline Vector::Vector( const char *text ) : x(0), y(0), z(0) {
    if (text) sscanf(text, "%f %f %f", &x, &y, &z);
}
""",
        )
    if path == "fgame/actor.cpp":
        # A scripted actor can turn before ChangeAnim has run even once.
        # Use ChangeAnim's idle speed until the first animation takes over.
        s = replace(
            s, "forwardspeed = 0; //FIXME", "forwardspeed = 0;\n\tmovespeed = 1;"
        )
        # The old gnome supplies an empty optional vector so that he can
        # specify the later knockback and pitch arguments. Keep the same
        # defaults as an omitted argument. An explicit "0 0 0" still wins.
        s = replace(
            s,
            "if ( ev->NumArgs() > 3 ) {\n\t\tattack_vector = ev->GetVector( 4 );",
            "if ( ev->NumArgs() > 3 && ev->GetString( 4 )[0] ) {\n"
            "\t\tattack_vector = ev->GetVector( 4 );",
        )
    if path == "fgame/steering.cpp":
        # A stationary actor has no time-to-target estimate. Aim at the
        # current target instead of multiplying zero velocity by infinity.
        s = replace(
            s, '#include "steering.h"', '#include "steering.h"\n#include <cmath>'
        )
        s = replace(
            s,
            "predictedposition = targetposition + targetvelocity * ( dist / maxspeed );",
            """float travel = maxspeed > 0 ? dist / maxspeed : 0;
    predictedposition = targetposition;
    if (std::isfinite(travel)) predictedposition += targetvelocity * travel;""",
        )
    if path == "fgame/bspline.cpp":
        s = replace(s, '#include "BSpline.h"', '#include "bspline.h"')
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
        # The first field of a retail .ssv is a four-byte Unix timestamp.
        # Preserve its wire size and zero-extend it through February 2106.
        s = replace(
            s,
            "int  time;                // real time of day",
            "uint32_t time;            // real time of day",
        )
        # Keep network and archive paths at 64 bytes. Only host paths grow.
        s = replace(s, "MAX_OSPATH\t\t\t260", "MAX_OSPATH\t\t\t1024")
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
    if path == "cgame/cg_commands.cpp":
        # A particle can emit children during the oldest-first list walk.
        # Recycling the tail then deletes the current emitter (or the saved
        # next node) mid-update. Use the existing failed-allocation path for
        # excess children, retaining normal recycling outside the walk.
        s = "static bool updatingTempModels;\n" + s
        s = replace(
            s,
            "commandManager.AddTempModels();",
            """updatingTempModels = true;
    commandManager.AddTempModels();
    updatingTempModels = false;""",
        )
        s = replace(
            s,
            "if ( !m_free_tempmodels ) {",
            "if ( !m_free_tempmodels ) {\n\t\tif (updatingTempModels) return NULL;",
        )
    if path in ("fgame/g_utils.cpp", "fgame/g_utils.h"):
        s = replace(
            s,
            "G_Trace( Vector &start, Vector &mins, Vector &maxs, Vector &end,",
            "G_Trace( Vector start, Vector mins, Vector maxs, Vector end,",
        )
    if path == "fgame/specialfx.h":
        s = replace(
            s,
            "\tSinkObject();",
            """    SinkObject();
    float RemainingTravel() const { return origin.z - (startpos.z - limit); }
    bool AtTravelLimit() {
        float remaining = RemainingTravel();
        return remaining < 0 || (remaining == 0 && !strncmp(TargetName(), "flusher", 7));
    }""",
        )
    if path == "fgame/specialfx.cpp":
        # Once it comes to rest exactly on the limit, let the flusher reset
        # its velocity just as it did after crossing the limit.
        s = replace(
            s,
            "if ( origin.z < ( startpos.z - limit ) ) {",
            "if ( AtTravelLimit() ) {",
            2,
        )
    if path == "fgame/g_phys.cpp":
        s = replace(s, '#include "entity.h"', '#include "entity.h"\n#include "scene.h"')
        s = replace(
            s,
            "move = part->velocity * level.frametime;",
            "move = AlicePusherStep(*part, level.frametime);",
        )
        s = replace(
            s,
            "Vector &in, Vector &normal, Vector &out",
            "Vector &in, Vector normal, Vector &out",
            2,
        )
    if path == "fgame/player.cpp":
        s = replace(s, '#include "player.h"', '#include "player.h"\n#include "scene.h"')
        # Both entry and subsequent updates sample the animated camera.
        for tabs in (5, 6):
            s = replace(
                s,
                ("\n" + "\t" * tabs).join(
                    f'bulletcam_ent->GetTag( gi.Tag_NumForName( bulletcam_ent->edict->s.modelindex, "tag_{tag}" ), &bulletcam_{field}, NULL, NULL, NULL );'
                    for tag, field in (("target", "target"), ("camera", "dest"))
                ),
                "AliceCameraTags(*this, *bulletcam_ent, bulletcam_target, bulletcam_dest);",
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
        # EventVar::Archive writes both numeric caches even when the event
        # only holds text or a vector. Keep the retail layout and initialize
        # the unused fields before they can be copied into a pending event.
        for param, init in (
            ("int val", "floatValue(0)"),
            ("float val", "intValue(0)"),
            ("Vector &vec", "intValue(0), floatValue(0)"),
        ):
            ctor = f"EventVar( {param} )"
            s = replace(s, ctor + " {", f"{ctor} : {init} {{")
        s = replace(s, "AddVector( Vector &vec )", "AddVector( Vector vec )", 2)
        s = replace(
            s,
            "void L_ClearEventList( void );",
            "void L_ClearEventList( void );\n#ifdef GAME_DLL\nvoid L_ProcessPendingEvents();\nvoid L_InitEvents();\n#endif",
        )
    if path == "common/listener.cpp":
        # Event uses a separate free list. Initialize the animation metadata
        # even when this slot used to hold an unrelated animation event.
        s, count = re.subn(
            r"^(Event::Event\([^\n]*\)) \{",
            r"\1 : anim_number(0), anim_frame(0) {",
            s,
            flags=re.MULTILINE,
        )
        if count != 7:
            raise ValueError("Unexpected Event constructors")
        for access in ("ev.", "ev->"):
            assignment = f"threadnum = {access}threadnum;"
            s = replace(
                s,
                assignment,
                f"{assignment}\n\tanim_number = {access}anim_number;\n\tanim_frame = {access}anim_frame;",
            )
        for param in ("const char *text", "str &text", "Entity *ent"):
            ctor = f"EventVar::EventVar( {param} )"
            s = replace(s, ctor + " {", ctor + " : intValue(0), floatValue(0) {")
        s = replace(s, "::delete[] ( (void *)event );", "::delete[] ( (char *)event );")
    if path == "common/class.cpp":
        # A four-byte prefix misaligns native C++ objects, including vtables.
        s = replace(s, "s += sizeof( int );", "s += 16;")
        # The game archives complete objects, including inactive mover flags,
        # actor timers and the unused tail of the script interpreter's stack.
        # Start those objects in cleared storage before any constructor runs.
        s = replace(
            s,
            "return p + 1;",
            """#ifdef GAME_DLL
    memset(p + 4, 0, s - 16);
#endif
    return p + 4;""",
        )
        s = replace(s, "p = ( (int *)ptr ) - 1;", "p = ( (int *)ptr ) - 4;")
    if path == "renderer/qgl.h":
        # Bind core GL 1.1 at link time. Optional extensions remain nullable.
        ext = s[s.index("// extensions will") : s.index("// windows systems")]
        functions = re.findall(
            r"\*\s*(qgl\w+)\s*\)", s[s.index("// windows systems") :]
        )
        assert len(functions) > 300
        s = "#pragma once\n#include <SDL3/SDL_opengl.h>\n" + ext
        s += '#include "targets.h"\n'
        for name in functions:
            call = name[3:]
            if call in ("DrawBuffer", "Viewport", "Scissor", "ReadPixels"):
                s += f"#define {name} Targets_{call}\n"
            else:
                s += f"#define {name} {name[1:]}\n"
    if path == "renderer/tr_shade_calc.c":
        s = region(
            s,
            "long myftol( float f )",
            "/*",
            "long myftol(float f) { return lrintf(f); }",
        )
    if path == "qcommon/snd_mix.c":
        s = region(
            s,
            "__declspec( naked )",
            "void S_TransferStereo16",
            """void S_WriteLinearBlastStereo16(void) {
    for (int i = 0; i < snd_linear_count; ++i) {
        int sample = snd_p[i] >> 8;
        snd_out[i] = sample < -32768 ? -32768 : sample > 32767 ? 32767 : sample;
    }
}""",
        )
    if path == "qcommon/common.c":
        # Sleep on the host's monotonic clock. The engine still needs an
        # advancing millisecond tick for uncapped rendering and timedemos.
        s = replace(
            s, '"com_maxfps", "60", CVAR_ARCHIVE', '"com_maxfps", "85", CVAR_ARCHIVE'
        )
        s = region(
            s,
            "// we may want to spin here if things are going too fast",
            "do {\n\t\tcom_frameTime = Com_EventLoop();",
            """extern void Sys_PaceFrame(int limit);
    Sys_PaceFrame(!com_dedicated->integer && !com_timedemo->integer ? com_maxfps->integer : 0);
    minMsec = 1;""",
        )
        s = replace(s, "#include <windows.h>\n#include <shlobj.h>", "")
        s = region(
            s,
            "const char *Com_GetMyGamesPath(",
            "const char *Com_GetArchiveFileName(",
            "",
        )
    if path == "qcommon/tiki_main.cpp":
        s = replace(s, "#include <windows.h>", "")
        s = replace(
            s,
            'MessageBox( NULL, text, "TIKI_Error.", MB_OK );',
            'Com_Printf("TIKI: %s\\n", text);',
        )
    if path == "qcommon/alias.c":
        # Restore the demo's bounded prefix scan. The 2011 routine tests
        # numfound without ever updating it. The unused 64-pointer scratch
        # array is needed only for the VC6 comparison in match_overlays.py.
        s = replace(
            s,
            "if ( ( *ptr )->alias_name[len] != '_' ) {",
            "if ( numfound < 64 && ( *ptr )->alias_name[len] != '_' ) {\n\t\t\tnumfound++;",
            2,
        )
        s = replace(
            s,
            "\t\tptr--;\n\t}\n\n\ti = index + 1;",
            "\t\tif (i) ptr--;\n\t}\n\n\ti = index + 1;",
        )
        # The demo advances the engine PRNG even for a miss.
        s = replace(
            s,
            "\t*min_index = -1;\n\t*max_index = -1;",
            "\t*total_weight = 0;\n\t*min_index = -1;\n\t*max_index = -1;",
        )
        s = replace(s, "/ 32768.0;", "/ 32768.0f;")
        s = replace(s, "weight > random_weight", "random_weight < weight")
    if path == "qcommon/files.c":
        s = region(s, "#include <windows.h>", "#include <errno.h>", "")
        # The recovered memory writer was disabled and its close callbacks
        # were empty. Keep a real handle and coalesce level archive writes.
        s = region(
            s,
            "static void FS_WriteMemoryFile(",
            "/*\n==============\nFS_Initialized",
            '#include "save_io.inc"\n',
        )
        s = replace(
            s,
            'fsh[f].handleFiles.file.o = fopen( ospath, "wb" );',
            """fsh[f].handleFiles.file.o = fopen( ospath, "wb" );
    fsh[f].memoryFile = fsh[f].handleFiles.file.o && AliceBufferArchive(filename);""",
        )
        s = region(
            s,
            "\tif ( fsh[f].memoryFile == 1 ) {\n\t\tif ( !strcmp(",
            "\tif (fsh[f].zipFile == qtrue) {",
            """    if (fsh[f].memoryFile) {
        int ok = AliceDrainArchive(&fsh[f], 0);
        if (fclose(fsh[f].handleFiles.file.o)) ok = 0;
        Com_Memset(&fsh[f], 0, sizeof(fsh[f]));
        if (!ok) Com_Error(ERR_DROP, "Could not finish writing the save file");
        return;
    }
""",
        )
        s = replace(
            s,
            "FS_WriteMemoryFile( &fsh[h], buffer, len );\n\t} else {",
            """if (AliceBufferWrite(&fsh[h], buffer, len)) return len;
        if (!AliceDrainArchive(&fsh[h], 1))
            Com_Error(ERR_DROP, "Could not flush the save file");
    }
    {""",
        )
        s = replace(s, "return fsh[f].memoryLength;", "return fsh[f].memoryPos;")
        # The 2011 pack has nine skins under names absent from the models.
        # Supply aliases only in that index, after reading all real entries.
        s = replace(
            s,
            "static pack_t *FS_LoadZipFile( char *zipfile )",
            '#include "remaster.inc"\n\nstatic pack_t *FS_LoadZipFile( char *zipfile, bool remaster )',
        )
        s = replace(
            s,
            "gi.number_entry * sizeof( fileInPack_t )",
            "(gi.number_entry + (remaster ? skinAliasCount : 0)) * sizeof( fileInPack_t )",
        )
        s = replace(
            s,
            "pack->buildBuffer = buildBuffer;",
            "pack->buildBuffer = buildBuffer;\n\tif (remaster) IndexRemasteredSkins(pack);",
        )
        s = replace(
            s,
            'Com_StartupVariable( "fs_cdpath" );',
            'Com_StartupVariable( "fs_cdpath" );\n\tCom_StartupVariable( "fs_remasteredModels" );',
        )
        s = region(
            s,
            "static void FS_AddGameDirectory( const char *path, const char *dir ) {",
            "\tQ_strncpyz( fs_gamedir, dir,",
            """#include "packages.inc"
static void FS_AddGameDirectory( const char *path, const char *dir ) {
    searchpath_t *search;
""",
        )
        s = region(
            s,
            "// find all pak files in this directory",
            "\n}\n\n/*\n================\nFS_Shutdown",
            "AliceMountPacks(path, dir);",
        )
        s = replace(
            s,
            "// add search path elements in reverse priority order",
            "languageMounted = false;",
        )
        s = replace(
            s,
            'fs_mapdir = Cvar_Get( "mapdir", "", 0 );',
            """if (g_eLanguage != LANGUAGE_ENGLISH && !languageMounted)
        Com_Error(ERR_FATAL, "Missing language data. Install %s or packs in %s under base.",
                  Loc_GetLanguagePak(), localePaths[g_eLanguage]);
    fs_mapdir = Cvar_Get( "mapdir", "", 0 );""",
        )
        # Some community PK3s contain paths longer than the original 79 bytes.
        # minizip leaves its output unterminated if a name does not fit.
        s = replace(s, "MAX_ZPATH\t\t\t80", "MAX_ZPATH\t\t\tMAX_OSPATH")
        s = replace(s, "pack->numfiles = gi.number_entry;", "pack->numfiles = 0;")
        s = region(
            s,
            "Q_strncpyz( buildBuffer[i].name,",
            "unzGoToNextFile(uf);",
            """fileInPack_t *entry = &buildBuffer[pack->numfiles++];
        Q_strncpyz(entry->name, filename_inzip, sizeof(entry->name));
        entry->zfi = *(unz_s *)uf;
        entry->len = file_info.uncompressed_size;
        entry->next = pack->hashTable[hash];
        pack->hashTable[hash] = entry;
        """,
        )
        s = replace(
            s,
            "Q_strlwr( filename_inzip );",
            """if (file_info.size_filename >= sizeof(filename_inzip)) {
            unzGoToNextFile(uf);
            continue;
        }
        Q_strlwr( filename_inzip );""",
        )
        # fs_cdpath is read-only media and fs_basepath is our writable profile.
        s = region(
            s, 'if ( strstr( qpath, "config.cfg"', "return ospath[toggle];", "\t"
        )
        s = region(s, "int FS_DosDirCompareName(", "static int paksort(", "")
        s = replace(
            s,
            'Cmd_AddCommand ("dir", FS_DosDir_f );',
            'Cmd_AddCommand ("dir", FS_Dir_f );',
        )
        s = replace(s, 'Cmd_AddCommand ("cd", FS_ChangeDir_f );', "")
        s = replace(s, 'Cmd_RemoveCommand( "cd" );', "")
        s = region(s, "struct _finddata_t", "struct tm", "struct stat fileinfo;")
        s = region(
            s,
            "handle = _findfirst(",
            "sprintf( date,",
            """if (stat(ospath, &fileinfo) == 0) {
        t = localtime(&fileinfo.st_mtime);""",
        )
        s = replace(s, "fileinfo.size", "(int)fileinfo.st_size")
        s = replace(s, "_findclose( handle );", "")
        s = region(
            s,
            "int FS_FreeDiskSpaceKB(",
            "void FS_CopyGameFile(",
            """int FS_FreeDiskSpaceKB(void) {
    return NativeFreeSpaceKB(fs_basepath->string);
}""",
        )
        s = replace(s, "struct stat", "NativeFileInfo", 3)
        s = replace(s, "stat(", "NativeStat(", 3)
        s = replace(s, "remove( ospath );", "NativeRemove( ospath );")
        s = replace(s, "fopen( ", "NativeFOpen( ", 6)
        s = replace(s, "fopen (netpath", "NativeFOpen (netpath")
    if path == "qcommon/unzip.c":
        s = replace(s, 'fin=fopen(path,"rb");', 'fin=NativeFOpen(path,"rb");', 2)
    if path in ("qcommon/files.c", "qcommon/unzip.c"):
        s = '#include "disk.h"\n' + s
    if path == "cgame/cg_public.h":
        s = replace(
            s,
            "int headnode, vec3_t origin, vec3_t angles",
            "int headnode, const vec3_t origin, const vec3_t angles",
        )
        for fn in ("R_AddRefEntityToScene", "R_AddRefSpriteToScene"):
            s = replace(s, fn + " )( refEntity_t", fn + " )( const refEntity_t")
        s = replace(
            s, "R_AddLightToScene )( vec3_t", "R_AddLightToScene )( const vec3_t"
        )
    if path == "renderer/tr_public.h":
        s = replace(s, "const char *(*CM_EntityString)", "char *(*CM_EntityString)")
    if path == "common/uiwindowmanager.cpp":
        # A pad press updates that physical control. The retail two-slot
        # cache only represents the keyboard and mouse on the Mac.
        s = replace(
            s,
            'if ( command == "" ) {',
            """if (key >= K_JOY1 && key <= K_JOY32) {
        uii.Key_SetBinding(key, command.c_str());
        return;
    }

    if ( command == "" ) {""",
        )
    if path == "common/uilabel.cpp":
        s = replace(
            s,
            "void UILabel::Draw( void ) {",
            '#include "pad_legend.inc"\nvoid UILabel::Draw( void ) {',
        )
        s = replace(
            s,
            "if ( text && *text ) {",
            """if (m_groupId == "group_control") {
        if (m_material && m_material->name == "controls_pc" &&
            m_frame.size.width == 640 && m_frame.size.height == 480)
            DiagramGlyphs(this, m_screenAlpha);
        str caption;
        if (DiagramTitle(this, caption)) {
            if (!caption.length()) return;
            UIRect2D frame = getClientFrame();
            float width = m_font->getWidth(caption.c_str(), -1) * m_fontScale;
            float scale = width > frame.size.width - 6 ? (frame.size.width - 6) / width : 1;
            m_font->setColor(UColor(m_foregroundColor.r, m_foregroundColor.g,
                                    m_foregroundColor.b, m_screenAlpha * m_foregroundColor.a));
            PrintJustified(m_font, frame, m_fontJustifyHoriz, m_fontJustifyVert, caption.c_str(),
                           m_fontAngle, m_fontSpacingX, m_fontSpacingY, scale, 1);
            return;
        }
    }
    if ( text && *text ) {""",
        )
    if path == "common/uibindbutton.h":
        s = replace(
            s,
            "void         CreateBindWidgets( void );",
            "void         CreateBindWidgets( void );\n\tconst char *ActionTitle(const char *command);",
        )
    if path == "common/uibindbutton.cpp":
        s = replace(
            s,
            "void UIBindButton::Clear( void ) {",
            """extern "C" const char *PadBindingLabel(const char *);
extern "C" bool PadClearBinding(const char *);

void UIBindButton::Clear( void ) {
    if (PadClearBinding(m_bindCommand.c_str())) return;""",
        )
        # The retail key art includes arrow icons. Clear the cached image
        # when switching to controller labels and restore it on mouse input.
        s = replace(
            s,
            "if ( m_bindingIndex > 0 ) {\n\t\tstr path;",
            """if ( m_bindingIndex > 0 ) {
        if (const char *label = PadBindingLabel(m_bindCommand.c_str())) {
            str text(label);
            if (m_hasKeyImage) {
                m_material = uWinMan.RegisterShader("ui/load/blank");
                m_hasKeyImage = false;
                m_keyString = "";
            }
            m_font->setColor(m_foregroundColor);
            int width = m_font->getWidth(text.c_str(), -1);
            float scale = width > frame.size.width - 4 ? (frame.size.width - 4) / width : 1;
            PrintJustified(m_font, frame, m_fontJustifyHoriz, m_fontJustifyVert,
                           text.c_str(), 0, 0, 0, scale, 1);
            return;
        }
        str path;""",
        )
    if path == "common/uifakkbindlist.cpp":
        s += """
const char *UIFakkBindList::ActionTitle(const char *command) {
    for (int i = 1; m_bind && i <= m_bind->binds.NumObjects(); ++i) {
        bind_item_t *item = m_bind->binds.ObjectAt(i);
        if (!Q_stricmp(item->command.c_str(), command)) return item->name.c_str();
    }
    return "...";
}
"""
        # The white active label disappears on the light part of the paper.
        # Give D-pad focus a contrasting band, below the fixed header row.
        s = 'extern "C" bool PadNavigatingMenu(void);\n' + s
        s = replace(
            s,
            "if ( m_activeRow == row ) {",
            """if ( m_activeRow == row ) {
                if (PadNavigatingMenu() && row >= top && row < top + m_vertScroll->m_pageHeight) {
                    float h = m_bind->commandheight;
                    DrawBox(0, (row - top + 1) * h, m_bind->commandwidth + m_bind->primarykeywidth,
                            h, UColor(0.12f, 0.08f, 0.04f, 0.68f), m_screenAlpha);
                }""",
        )
        # Clear the selected row from either column, as Enter already does.
        s = replace(
            s,
            "if ( key == K_BACKSPACE || key == K_DEL ) {\n"
            "\t\twidget = m_bindWidgets.ObjectAt( m_activeColumn + 2 * m_activeRow );",
            "if ( key == K_BACKSPACE || key == K_DEL ) {\n"
            "\t\twidget = m_bindWidgets.ObjectAt( 2 + 2 * m_activeRow );",
        )
    if path == "common/ulist.h":
        s = replace(s, "AddTail( T &tail", "AddTail( const T &tail", 2)
    if path == "common/uilistctrl.cpp":
        # Use the float overload explicitly, including when the SDK math.h
        # precedes libc++ on the renderer's include path.
        s = replace(s, "#include <cmath>", "#include <math.h>")
        s = replace(s, "abs( ", "fabsf( ", 3)
    if path == "qcommon/cl_ui.cpp":
        s = replace(
            s, "mapname[strchr( s, '$' ) - s]", "mapname[(int)(strchr( s, '$' ) - s)]"
        )
        s = replace(
            s,
            "qboolean UI_MenuUp( void ) {",
            """qboolean UI_MenuTransition( void ) {
    return menuManager.isLocked() ? qtrue : qfalse;
}

qboolean UI_BindListActive( void ) {
    Menu *menu = menuManager.CurrentMenu();
    UIWidget *list = uWinMan.ActiveControl();
    if (list && !strcmp(list->getClassname(), "UIBindButton")) list = list->getParent();
    return menu && menu->m_name == "controls" && list && !menuManager.isLocked() &&
           !strcmp(list->getClassname(), "UIFakkBindList") ? qtrue : qfalse;
}

qboolean UI_SaveGridActive( void ) {
    Menu *menu = menuManager.CurrentMenu();
    UIWidget *list = uWinMan.ActiveControl();
    if (!menu || menu->m_name != "loadsave" || !list ||
        strcmp(list->getName(), "LoadSaveList") || menuManager.isLocked())
        return qfalse;
    UIWidget *dialog = list->findSibling("DeleteConfirm");
    return dialog && dialog->isEnabled() && dialog->IsVisible() ? qfalse : qtrue;
}

qboolean UI_MenuUp( void ) {""",
        )
    if path == "common/uifakkloadgameclass.cpp":
        # The old _findfirst backend accepted "save/*.ssv" as a directory.
        # SDL and the pack index both take the directory and suffix separately.
        s = region(
            s,
            "\tconst char  *path;\n\n\tpath = Com_GetArchiveFileName(",
            "\tfor ( i = 0; i < numFiles; i++ ) {",
            """
    DeleteAllItems();
    files = FS_ListFiles( SAVEGAME_DIRECTORY, "." SAVEGAME_SERVER_EXTENSION, &numFiles );
""",
        )
        s = replace(
            s,
            "FS_Read( &save, sizeof( save ), f );\n\t\tFS_FCloseFile( f );",
            """int bytes = FS_Read( &save, sizeof( save ), f );
        FS_FCloseFile( f );
        if ( bytes != sizeof( save ) ) {
            continue;
        }
        save.mapName[sizeof( save.mapName ) - 1] = 0;
        save.saveName[sizeof( save.saveName ) - 1] = 0;""",
        )
        s = replace(
            s, "number = str( save.time );", 'number = va( "%u", (unsigned)save.time );'
        )
        # A manual save and the preceding autosave can share a second.
        # Break ties by slot name (the game appends a four-digit counter),
        # so the default selection is independent of directory iteration.
        setup = "void UIFAKKLoadGameClass::SetupFiles( void ) {"
        s = replace(
            s,
            setup,
            """static int CompareSaves( const void *a, const void *b ) {
    UIListCtrlItem *left = *(UIListCtrlItem *const *)a;
    UIListCtrlItem *right = *(UIListCtrlItem *const *)b;
    int order = UIListCtrl::StringNumberCompareFunction( left, right, 2 );
    if ( order ) return order;
    return Q_stricmp( left->getListItemString( 3 ).c_str(),
                      right->getListItemString( 3 ).c_str() );
}

"""
            + setup,
        )
        s = replace(s, "SortByColumn( 2 );", "m_itemlist.Sort( CompareSaves );")
        # UIListCtrl compares signed ints. Move the unsigned epoch into
        # signed order without changing the timestamp used for display.
        s = replace(
            s,
            "return atol( m_strings[index].c_str() );",
            """if ( index == 2 ) {
        return (int)((int64_t)strtoul( m_strings[2].c_str(), NULL, 10 ) - 2147483648LL);
    }
    return atol( m_strings[index].c_str() );""",
        )
        s = region(
            s,
            "\tconst char *oldlocale;",
            "\tchar        buffer[128];",
            "\tstruct tm   utc;",
        )
        # The Windows locale names fail on macOS. Use the active time
        # locale, without changing it for every other thread on each draw.
        s = region(
            s,
            "\t\tt = atol( m_strings[2].c_str() );",
            "\t\tif ( timestring.length() > 1 ) {",
            """        t = (time_t)strtoul( m_strings[2].c_str(), NULL, 10 );
        if ( !gmtime_r( &t, &utc ) || !strftime( buffer, sizeof( buffer ), "%c", &utc ) ) {
            break;
        }
        timestring = buffer;""",
        )
    if path == "renderer/tr_draw.c":
        # The unreferenced Windows splash is the sole consumer of five images
        # embedded in alice.exe. Normal loading screens use the mounted media.
        s, splash = s.split('#include "loading_image.h"')
        if "void DrawInitialLoadingScreen(" not in splash:
            raise ValueError("Unexpected loading screen source")
        s = s.rstrip() + "\n"
    if path in ("common/menu.cpp", "common/fakkinventory.cpp"):
        s = replace(
            s,
            "\n}\n#pragma warning( default : 4716 )",
            "\n\treturn 1;\n}\n#pragma warning( default : 4716 )",
            2 if path == "common/menu.cpp" else 1,
        )
    if path == "common/menumanager.cpp":
        a = s.index("void MenuManager::SaveCVars(")
        b = s.index("\n}", a)
        s = (
            s[:a]
            + replace(s[a:b], "menu->CheckRestart();", "menu->CheckRestart(name);", 2)
            + s[b:]
        )
        s = replace(
            s,
            "return menu->RestoreCVars( name );\n\t}\n}",
            "return menu->RestoreCVars( name );\n\t}\n\treturn false;\n}",
        )
    if path == "common/menu.h":
        s = replace(
            s, "CheckRestart( void );", "CheckRestart( const char *group = NULL );"
        )
    if path == "common/menu.cpp":
        # The console can change m_pitch after CL_Init. Snapshot its current
        # sign when opening Settings, before saving the checkbox for Cancel.
        s = replace(
            s,
            "void Menu::SaveCVars( const char *name ) {",
            """void Menu::SaveCVars( const char *name ) {
    if (!name && m_name == "controls")
        UI_SetCvarInt("m_invert_pitch", UI_GetCvarFloat("m_pitch", 0.022f) < 0);""",
        )
        s = replace(
            s,
            "void Menu::CheckRestart( void )",
            "void Menu::CheckRestart( const char *group )",
        )
        s = replace(
            s,
            "cvar = uii.Cvar_Find( widget->m_cvarName.c_str() );",
            "if (group && widget->m_groupId != group) continue;\n\t\t\tcvar = uii.Cvar_Find( widget->m_cvarName.c_str() );",
        )
        # The SDL input devices survive renderer and sound restarts.
        s = replace(s, "; in_restart\\n", "\\n", 2)
    if path in ("common/uicheckbox.cpp", "common/uislider.cpp"):
        # The disc has no highlight.tga. RegisterShader still returns a
        # material, but drawing handle zero hides the check mark or thumb
        # behind the opaque default texture. Tint the underlying art instead.
        bounds = (
            "m_indent, y, m_checkWidth, m_checkHeight"
            if path == "common/uicheckbox.cpp"
            else "pos - m_thumbWidth * 0.5, 0, m_thumbWidth, m_frame.size.height"
        )
        draw = f"DrawPicStretched( {bounds}, 0, 0, 1, 1, highlight_material->hMat );"
        s = replace(
            s,
            draw,
            f"""if ( highlight_material->hMat ) {{
            {draw}
        }} else {{
            DrawBox( {bounds}, UColor( 0.1f, 0.5f, 0.5f, 0.45f ), m_screenAlpha );
        }}""",
        )
    if path == "common/uicheckbox.cpp":
        # The mouse checkbox has two hard-coded commands outside the normal
        # cvar snapshot. ApplyMenuPitch handles them when the page is saved.
        s = replace(
            s,
            "m_checked = !m_checked;\n\tif ( m_checked ) {",
            """m_checked = !m_checked;
    if (m_cvarName == "m_invert_pitch") {
        m_pressed = false;
        UpdateCvar();
        return;
    }
    if ( m_checked ) {""",
        )
    if path == "common/uilist.cpp":
        # The disc ships with seven hard-coded Win32 indices. The client
        # supplies the native mode list after both menu layouts have loaded.
        s = replace(
            s,
            "AddItem( item, alias );",
            'if (m_cvarName != "r_mode") AddItem( item, alias );',
        )
        # Pressed also recomputes hit regions after changing the viewport.
        s = replace(
            s,
            "void UIList::FrameInitialized( void ) {",
            "void UIList::FrameInitialized( void ) {\n\tdelete m_prevRegion;\n\tdelete m_nextRegion;",
        )
    if path == "renderer/tr_shade_calc.c":
        s = replace(s, "unsigned char invModulate[3];", "unsigned char invModulate[4];")
    if path == "renderer/tr_init.c":
        s = replace(s, "cvar_t\t*fps;", "extern cvar_t *fps;")
        s = replace(s, "(int)tess.xyz", "(uintptr_t)tess.xyz")
    if path == "qcommon/msg.c":
        # The delta stream does not transmit msec or padding. Initialize
        # both before the server passes the entire command to Player, which
        # retains it and archives the original 20-byte record.
        read_cmd = (
            "void MSG_ReadDeltaUsercmd( msg_t *msg, usercmd_t *from, usercmd_t *to ) {"
        )
        s = replace(s, read_cmd, read_cmd + "\n\tCom_Memset(to, 0, sizeof(*to));")
        for ty in ("playerState_t", "entityState_t"):
            s = replace(s, "(int)&((" + ty + "*)0)->x", "(int)offsetof(" + ty + ", x)")
    if path == "qcommon/sv_ccmds.c":
        # Quick actions reach the command buffer even when the animating
        # menu ignores button presses. Loading then can leave the UI paused.
        # Do not change the separate automatic save/load path on a map change.
        s = replace(
            s,
            "if ( !developer->integer && GetIntroStage() != -1 ) {",
            "if ( UI_MenuTransition() || ( !developer->integer && GetIntroStage() != -1 ) ) {",
            2,
        )
        s = replace(
            s,
            "qboolean SV_ArchiveLevelFile( qboolean loading ) {",
            "void NativeArchiveSample(const char *action);\n"
            "qboolean SV_ArchiveLevelFile( qboolean loading ) {",
        )
        s = replace(
            s,
            "ge->WriteLevel( filename, qfalse );",
            'NativeArchiveSample("write");\n\tge->WriteLevel( filename, qfalse );',
        )
        s = replace(
            s,
            "success = ge->ReadLevel( filename );",
            'success = ge->ReadLevel( filename );\n\t\tif (success) NativeArchiveSample("read");',
        )
    if path == "qcommon/sv_snapshot.c":
        s = replace(s, "( qboolean )portal, sky", "portal != NULL, sky", 4)
    if path == "qcommon/cm_polylib.c":
        s = replace(
            s,
            "(int)((winding_t *)0)->p[w->numpoints]",
            "offsetof(winding_t, p) + sizeof(w->p[0]) * w->numpoints",
        )
    if path == "qcommon/cm_patch.c":
        # hedge2 contains cells where neither triangle defines a plane.
        # Discard them before the edge code tries to use planes[-1]. A
        # single good triangle still supplies the normal for either edge.
        s = replace(
            s,
            "borders[EN_TOP] = -1;",
            """if (gridPlanes[i][j][0] == -1 && gridPlanes[i][j][1] == -1)
                continue;
            borders[EN_TOP] = -1;""",
        )
        s = replace(
            s,
            "if ( gridPlanes[i][j][0] == -1 ) {\n\t\t\t\t\tcontinue;\t\t// degenrate\n\t\t\t\t}",
            "",
        )
    if path == "renderer/tr_bsp.c":
        s = replace(
            s,
            "( int ) &((srfSurfaceFace_t *)0)->points[numPoints]",
            "offsetof(srfSurfaceFace_t, points) + numPoints * sizeof(((srfSurfaceFace_t *)0)->points[0])",
        )
    if path in ("renderer/tr_model.c", "renderer/tr_animation.c"):
        header = "md4" if path.endswith("tr_model.c") else "header"
        s = replace(
            s,
            "(int)( &((md4Frame_t *)0)->bones[ " + header + "->numBones ] )",
            "offsetof(md4Frame_t, bones) + sizeof(md4Bone_t) * "
            + header
            + "->numBones",
        )
    # CIK is a serialized Win32 structure. Repurpose its unused 32-bit pointer
    # slot as an index and own the live alias list in the native cache entry.
    if path == "qcommon/qfiles.h":
        s = replace(s, "void  *alias_list;", "uint32_t cache_slot;")
        s = replace(
            s,
            "} dtiki_t;",
            "} dtiki_t;\ntypedef char check_cik_abi[offsetof(dtiki_t, ofs_animdefs) == 360 ? 1 : -1];",
        )
    if path == "qcommon/tiki_main.cpp":
        s = replace(s, "} tikicache_t;", "    void *alias_list;\n} tikicache_t;")
        s = replace(s, "tiki->alias_list = NULL;", "")
        s = replace(s, "tiki->alias_list", "tikicache[tiki->cache_slot].alias_list", 23)
        s = replace(
            s,
            "cache->tiki = tiki;",
            "cache->tiki = tiki;\n\ttiki->cache_slot = (uint32_t)(cache - tikicache);",
        )
    # Inline BSP models allocate separate index arrays. Win32 encoded the
    # difference of unrelated allocations as a signed int. Retain slices.
    if path == "qcommon/cm_local.h":
        for field in ("firstLeafBrush", "firstLeafSurface"):
            s = replace(s, "int\t\t\t" + field + ";", "int *" + field + ";")
    if path == "qcommon/cm_load.c":
        for field, base in (
            ("firstLeafBrush", "cm.leafbrushes"),
            ("firstLeafSurface", "cm.leafsurfaces"),
        ):
            s = replace(s, "indexes - " + base + ";", "indexes;")
            s = replace(s, field + " = -1;", field + " = NULL;")
            s = replace(
                s,
                field + " = LittleLong( in->" + field + " );",
                field + " = " + base + " + LittleLong( in->" + field + " );",
            )
        s = replace(
            s,
            "box_model.leaf.firstLeafBrush = cm.numLeafBrushes;",
            "box_model.leaf.firstLeafBrush = cm.leafbrushes + cm.numLeafBrushes;",
        )
    if path in ("qcommon/cm_trace.c", "qcommon/cm_test.c"):
        s = replace(
            s,
            "cm.leafbrushes[leaf->firstLeafBrush+k]",
            "leaf->firstLeafBrush[k]",
            2 if path.endswith("trace.c") else 3,
        )
        if path.endswith("trace.c"):
            s = replace(
                s,
                "cm.leafsurfaces[ leaf->firstLeafSurface + k ]",
                "leaf->firstLeafSurface[k]",
                2,
            )
    if path == "qcommon/cm_marks.c":
        # Playback has no server world. Project moving-object marks against
        # the snapshot's inline BSPs, using the same interpolated transforms
        # and brush clipping as local play.
        s = region(
            s,
            "numEntities = SV_AreaEntities(",
            "AnglesToAxis( angles, axis );",
            """if (numFragments >= maxFragments) return numFragments;
    numEntities = clc.demoplaying ? cl.snap.numEntities :
        SV_AreaEntities(mins, maxs, entityList, 30);
    for (j = 0; j < numEntities; ++j) {
        const entityState_t *state;
        if (clc.demoplaying) {
            state = &cl.parseEntities[(cl.snap.parseEntitiesNum + j) & (MAX_PARSE_ENTITIES - 1)];
            if (state->solid != SOLID_BMODEL || state->modelindex <= 0 ||
                state->modelindex >= CM_NumInlineModels()) continue;
            cmod = CM_ClipHandleToModel(CM_InlineModel(state->modelindex));
        } else {
            ent = SV_GentityNum(entityList[j]);
            if (!ent->contents || !ent->bmodel) continue;
            state = &ent->s;
            cmod = CM_ClipHandleToModel(SV_ClipHandleForEntity(ent));
        }
        {
            leaf = &cmod->leaf;
            cge->CG_GetInterpState(state->number, origin, angles);""",
        )
        s = replace(
            s, "cm.leafbrushes[ leaf->firstLeafBrush + k ]", "leaf->firstLeafBrush[k]"
        )
    if path == "renderer/tr_main.c":
        s = region(
            s,
            "#define\tSWAP_DRAW_SURF",
            "/* this parameter",
            """static inline void SWAP_DRAW_SURF(void *a, void *b) {
    drawSurf_t *left = a, *right = b, temp = *left;
    *left = *right;
    *right = temp;
}""",
        )
        s = region(
            s,
            "if ( sizeof(drawSurf_t) != 8 )",
            "/* Note: the number of stack entries",
            "",
        )
    # The 2000 media has the original UI and configuration inside pak0.
    if path == "common/uilayout.cpp":
        s = "#include <algorithm>\n#include <string>\n#include <vector>\n" + s
        s = replace(
            s,
            "UILayout::UILayout( const char *name ) {",
            "UILayout::UILayout( const char *name ) {\n\tm_currentContainer = NULL;",
        )
        s = replace(
            s,
            "void UILayout::Load( const char *name ) {",
            '#include "settings.inc"\nvoid UILayout::Load( const char *name ) {',
        )
        s = replace(
            s,
            "ProcessCommands();\n\t\tdelete m_script;",
            """ProcessCommands();
        if (!strcmp(name, "ui/controls.urc") && m_currentContainer) {
            const std::string pane = NativeSettings(g_eLanguage);
            m_script->Parse(pane.c_str(), (int)pane.size(), "native-settings");
            ProcessCommands();
            CompleteSettingsOrder(m_currentContainer);
        }
        delete m_script;""",
        )
        s = replace(
            s,
            "m_script->LoadFile( filename.c_str() );",
            "if (uii.ReadFile(filename.c_str(), NULL, 1) <= 0) filename = name;\n\t\tm_script->LoadFile( filename.c_str() );",
        )
    if path == "qcommon/common.c":
        s = replace(
            s,
            "if ( g_eLanguage == LANGUAGE_FRENCH ) {\n\t\tCbuf_AddText",
            'if (g_eLanguage == LANGUAGE_FRENCH && FS_ReadFileEx("default_pc_fra.cfg", NULL, qtrue) > 0) {\n\t\tCbuf_AddText',
        )
        s = replace(
            s,
            'Cbuf_AddText ("exec default_pc.cfg\\n");',
            'Cbuf_AddText(FS_ReadFileEx("default_pc.cfg", NULL, qtrue) > 0 ? "exec default_pc.cfg\\n" : "exec default.cfg\\n");',
        )
        # The disc disables the console in default.cfg. Keep profile and
        # command-line overrides later in the normal startup sequence.
        menu = r'Cbuf_AddText ("exec menu.cfg\n");'
        s = replace(s, menu, r'Cbuf_AddText ("seta ui_console 1\n");' + "\n\t" + menu)
        # The 2011 media includes a stock config.cfg with unbindall. Seed
        # F2 after that file, only until the user has saved a profile.
        s = '#include "disk.h"\n' + s
        localized = r'Cbuf_AddText ("exec localized.cfg\n");'
        s = replace(
            s,
            localized,
            r"""extern char *FS_BuildBaseOSPath(const char *, qboolean);
    NativeFileInfo profile;
    if ((!Q_stricmp(configName, "config.cfg") || !Q_stricmp(configName, "config_pc_fra.cfg")) &&
        NativeStat(FS_BuildBaseOSPath(configName, qtrue), &profile) != 0)
        Cbuf_AddText("bind F2 toggleconsole\n");
    """
            + localized,
        )
    if path == "qcommon/cl_ui.cpp":
        # The retail cvar defaults to disabled. Create the floating console
        # on first use, without enabling developer mode or its mini-console.
        s = replace(
            s,
            'Cvar_Get( "ui_console", "0", CVAR_ARCHIVE );',
            'Cvar_Get( "ui_console", "1", CVAR_ARCHIVE );',
        )
        s = replace(
            s,
            "if ( ui_console->integer || developer->integer > 0 ) {",
            "if ( developer->integer > 0 ) {",
        )
        s = replace(
            s,
            "void UI_ToggleConsole( void ) {",
            "void UI_ToggleConsole( void ) {\n"
            "\tif (!fakk_console && ui_console && ui_console->integer) UI_ToggleConsole_f();",
        )
        s = replace(
            s, '"FAKK2 Console", UBlue, UWhite', '"Alice Console", URed, UWhite'
        )
        s = replace(
            s,
            "void UI_SetCvars( void ) {",
            """extern "C" void ApplyMenuDisplay(void);
extern "C" void ApplyMenuPitch(void);
void UI_SetCvars( void ) {
    if (Cmd_Argc() <= 1 || !strcmp(Cmd_Argv(1), "group_video")) ApplyMenuDisplay();
    if (Cmd_Argc() <= 1 || !strcmp(Cmd_Argv(1), "group_game")) ApplyMenuPitch();""",
        )
        s = replace(
            s,
            "for ( j = 0; j < g_NumValidRes; j++ ) {",
            """int current = (int)Cvar_VariableValue("r_mode");
            int duplicate = -1;
            for (j = 1; j < g_NumValidRes; ++j) {
                if (g_ValidResolutions[j].width == g_ValidResolutions[0].width &&
                    g_ValidResolutions[j].height == g_ValidResolutions[0].height)
                    duplicate = current == j ? 0 : j;
            }
            for ( j = 0; j < g_NumValidRes; j++ ) {
                if (j == duplicate) continue;""",
        )
        s = replace(
            s,
            "void UI_Update( void ) {",
            'extern "C" void PadDrawHints(void);\nvoid UI_Update( void ) {',
        )
        s = replace(
            s, "\tUI_DrawMessageBox();", "\tPadDrawHints();\n\tUI_DrawMessageBox();"
        )
        s = replace(
            s,
            'uWinMan.RegisterShader( "INT/legalplate.tga" )',
            'uWinMan.RegisterShader(FS_ReadFileEx("INT/legalplate.tga", NULL, qtrue) > 0 ? "INT/legalplate.tga" : "gfx/2d/legalplate.tga")',
        )
    if path == "win32/mss.h":
        s = replace(
            s, "typedef U32\t\t\t\t\tH3DPOBJECT;", "typedef HSAMPLE H3DPOBJECT;"
        )
    if path == "qcommon/snd_local.h":
        s = replace(
            s, "extern int ( AILCALL *AIL_sample_status )( HSAMPLE handle );", ""
        )
        s = replace(
            s,
            "void\t\t\t*data;",
            "void *data;\n    int encoded_bytes, pcm_start, pcm_rate;",
        )
    if path == "qcommon/snd_music.c":
        s = replace(s, "char         *buffer;", "void         *buffer;")
    if path == "qcommon/snd_dma.c":
        s = replace(s, '"s_loadas8bit", "1"', '"s_loadas8bit", "0"')
    if path == "qcommon/cl_input.c":
        # The retail mouse slider used to scale joystick yaw and pitch too.
        # SDL stick look already applies the separate joy_sensitivity setting.
        s = replace(
            s, " / 32768.0 * ( cl_sensitivity->value / 5.0 );", " / 32768.0;", 3
        )
        # Preserve the original mouse preference in Auto. Explicit choices
        # change stick pitch only, leaving mouse and sensor input untouched.
        s = replace(
            s,
            "if ( m_pitch->value < 0 ) {",
            'int inverted = Cvar_VariableIntegerValue( "joy_invertY" );\n'
            "\tif ( inverted < 0 ? m_pitch->value < 0 : inverted ) {",
        )
        s = replace(
            s,
            '#include "client.h"',
            '#include "client.h"\n#include "bg_public.h"\n#include "gamepad.h"',
        )
        s = replace(
            s, "CL_JoystickMove( &cmd );", "CL_JoystickMove( &cmd );\n\tGyroMove();"
        )
        s = replace(
            s,
            "void IN_UpDown(void) {IN_KeyDown(&in_up);}",
            """void IN_UpDown(void) {
    if (cls.state == CA_ACTIVE && (cl.snap.ps.stats[STAT_CINEMATIC] & 1)) return;
    IN_KeyDown(&in_up);
}""",
        )
    if path == "qcommon/snd_mem.c":
        s = replace(
            s,
            "sfx->data = Z_TagMalloc( size, TAG_SOUND );",
            "sfx->encoded_bytes = size;\n\t\tsfx->data = Z_TagMalloc( size, TAG_SOUND );",
        )
        s = replace(
            s,
            "sfx->data = hdr;",
            "sfx->data = hdr;\n\tsfx->encoded_bytes = sfx->soundLength + info->dataofs;",
        )
    if path == "qcommon/snd_mem.c":
        s = replace(
            s,
            "sfx->duration = ( float )info.samples",
            """sfx->pcm_start = info.dataofs;
            sfx->pcm_rate = info.rate;
            sfx->duration = ( float )info.samples""",
        )
    if path == "qcommon/cvar.c":
        # The disc and 2011 configs supply opposite fullscreen defaults.
        # An explicit choice can equal the renderer default and still need
        # to override the media config on the next launch.
        s = replace(
            s,
            "if ( strcmp( var->resetString, s ) ) {",
            'if (!Q_stricmp(var->name, "r_fullscreen") || strcmp(var->resetString, s)) {',
        )
    if path == "qcommon/cl_main.c":
        s = replace(
            s,
            "if ( buf.cursize > buf.maxsize ) {",
            "if ( buf.cursize < 0 || buf.cursize > buf.maxsize ) {",
        )
        s = replace(
            s,
            "if ( buf.cursize == -1 ) {",
            'if ( buf.cursize == -1 ) {\n\t\tCom_Printf("DEMO end %s\\n", clc.demoName);',
        )
    if path == "qcommon/cl_parse.c":
        # Report only accepted snapshots. The independent recording reader
        # checks the exact interleaving of gamestates and snapshot headers.
        s = "void NativeDemoPacket(int state);\n" + s
        s = replace(
            s, "cl.snap = newSnap;", "cl.snap = newSnap;\n\tNativeDemoPacket(0);"
        )
        s = replace(
            s, "CL_StartHunkUsers();", "CL_StartHunkUsers();\n\tNativeDemoPacket(1);"
        )
        s = replace(
            s,
            "MSG_ReadData( msg, &newSnap.areamask, len);",
            """if (len < 0 || len > sizeof(newSnap.areamask))
        Com_Error(ERR_DROP, "Invalid snapshot area mask");
    MSG_ReadData(msg, &newSnap.areamask, len);""",
        )
    if path == "qcommon/client.h":
        s = replace(
            s,
            "void\tCL_PlayCinematic_f( void );",
            "void\tCL_PlayCinematic_f( void );\n"
            "void CL_PlayCinematic(const char *arg, const char *s);\n"
            "qboolean UI_TitleMenuActive(void);",
        )
    if path == "qcommon/cl_keys.c":
        # Otherwise the next keyboard edit silently replaces a pad binding
        # whenever that action has fewer than two keyboard or mouse keys.
        s = replace(
            s,
            "*key2 = -1;\n\n\tfor ( i = 0 ; i < MAX_KEYS ; i++ ) {",
            """*key2 = -1;

    for ( i = 0 ; i < MAX_KEYS ; i++ ) {
        if (i >= K_JOY1 && i <= K_JOY32) continue;""",
        )
        # A bound console key must reach the toggle even while the console
        # has keyboard focus. Ignore autorepeat and allow menu rebinding.
        s = replace(
            s,
            "} else if ( key == '`' || key == '~' ) {\n\t\tif ( down ) {",
            """} else if (keys[key].binding && !Q_stricmp(keys[key].binding, "toggleconsole")
               && !UI_BindActive()) {
        if (down && keys[key].repeats == 1) {""",
        )
        # Consume the key-up too. Otherwise clicking through the title
        # screen can activate a button under the pointer on the main menu.
        anchor = "\tif ( key == K_ALT ) {"
        s = replace(
            s,
            anchor,
            """    static qboolean title_keys[MAX_KEYS];
    if (title_keys[key]) {
        if (!down) title_keys[key] = qfalse;
        return;
    }
    if (down && UI_TitleMenuActive()) {
        title_keys[key] = qtrue;
        if (key == K_ESCAPE || key == K_ENTER || key == K_KP_ENTER ||
            key == K_SPACE || key == K_MOUSE1) {
            UI_ForceMenuOff(qtrue);
            UI_ForceMenu("main");
        }
        return;
    }

"""
            + anchor,
        )
    if path == "qcommon/cl_cin.c":
        # A deliberately silent session can still play the video.
        s = replace(
            s, '#include "cdapfn.h"', '#include "cdapfn.h"\nextern int s_soundStarted;'
        )
        for call in ("S_MILES_Preload_MP3File", "S_MILES_Play_LoadedMP3"):
            s = replace(s, f"if ( !{call}(", f"if ( s_soundStarted && !{call}(")
        # Decode frame zero when the movie opens. The original waits for
        # a wall-clock tick before it can return and start the soundtrack.
        s = replace(
            s,
            "cin->tfps = (unsigned long)( ( Com_Milliseconds() - cin->startTime ) * cin->roqFPS ) / 1000;",
            "cin->tfps = 1 + (int64_t)(Com_Milliseconds() - cin->startTime) * cin->roqFPS / 1000;",
        )
        s = replace(s, "cin->tfps != cin->numQuads", "cin->tfps > cin->numQuads")
        # The last buffered chunk used to trigger EOF before it was decoded.
        # Count bytes on consumption and end playback on the next clock tick.
        s = replace(s, "file[65536];", "file[65536 + 8];")
        s = replace(s, "cin->RoQPlayed = 24;", "cin->RoQPlayed = 8;")
        interrupt = "static void RoQInterrupt( byte *framedata ) {"
        s = replace(s, interrupt, '#include "roq.inc"\n\n' + interrupt)
        s = replace(
            s,
            "redump:\n\tswitch ( cin->roq_id )",
            "\tcin->RoQPlayed += cin->RoQFrameSize + 8;\nredump:\n\tswitch ( cin->roq_id )",
        )
        s = region(
            s,
            "// read in next frame data",
            "framedata += cin->RoQFrameSize;",
            "// read in next frame data\n\tif ( cin->RoQPlayed == cin->ROQSize && !cin->inMemory ) return;",
        )
        s = replace(
            s,
            "Sys_StreamedRead( cin->file, cin->RoQFrameSize + 8, 1, cin->iFile );\n\tcin->RoQPlayed += cin->RoQFrameSize + 8;",
            "if ( !ReadRoQChunk() ) cin->status = FMV_EOF;",
        )
        s = replace(
            s,
            "FS_Read( cin->file, cin->RoQFrameSize + 8, cin->iFile );",
            "if ( !ReadRoQChunk() ) { RoQShutdown(); return; }",
        )
        # Each RoQ RGBA pixel is four bytes. LP64 long would skip two pixels.
        s = replace(
            s, "RoQFetchInterlaced( long *src )", "RoQFetchInterlaced( uint32_t *src )"
        )
        s = replace(s, "long\t*dst;", "uint32_t *dst;")
        s = replace(s, "(long *)cin->buf2", "(uint32_t *)cin->buf2")
        s = replace(
            s, "RoQFetchInterlaced( (long *)", "RoQFetchInterlaced( (uint32_t *)", 2
        )
    if path == "fgame/archive.cpp":
        # Packages contain Win32 archiver records, including the AI path graphs.
        # Both object sizes and string lengths use four bytes on disk.
        s = replace(s, "size_t s;\n\n\ts = 0;", "uint32_t s;\n\n\ts = 0;")
        s = replace(
            s,
            "gi.FS_Write( &size, sizeof( size ), file );",
            """if (size > UINT32_MAX) {
        FileError("Archive record too large.");
        return;
    }
    uint32_t encoded = LittleLong((uint32_t)size);
    gi.FS_Write(&encoded, sizeof(encoded), file);""",
        )
        s = replace(s, "sizeof( &index )", "sizeof( index )")
        s = replace(
            s,
            "if ( ( pos + size ) > ( buffer + length ) )",
            "if ( size > length - Pos() )",
        )
        s = replace(
            s,
            "readfile.Read( &s, sizeof( s ) );",
            """if (!readfile.Read(&s, sizeof(s))) {
            FileError("Truncated record size.");
            return 0;
        }""",
        )
        s = replace(
            s,
            "data = new char[s + 1];",
            """if (s > readfile.Length() - readfile.Pos()) {
                    FileError("Truncated archive string.");
                    return;
                }
                data = new char[s + 1];""",
        )
        s = replace(
            s,
            "classpointerList.Resize( num );",
            """if (num < 0 || (size_t)num > readfile.Length() / 4) {
        FileError("Invalid object count.");
        return qfalse;
    }
    classpointerList.Resize( num );""",
        )
    if path == "qcommon/qcommon.h":
        s = replace(
            s,
            "qboolean    UI_MenuUp( void );",
            "qboolean    UI_MenuUp( void );\nqboolean    UI_MenuTransition( void );\n"
            "qboolean    UI_SaveGridActive( void );\nqboolean    UI_BindListActive( void );",
        )
        s = replace(
            s,
            "void SetIntroStage( int stage );",
            "qboolean Com_DirectStart(void);\nvoid SetIntroStage( int stage );",
        )
    if path == "qcommon/common.c":
        # A test clock is stationary between frames. Still drain the real
        # event queue, then use that clock's step instead of spinning for time.
        s = replace(
            s,
            "com_frameTime = Com_EventLoop();",
            """extern int step_ms;
        com_frameTime = Com_EventLoop();
        if (step_ms) {
            msec = step_ms;
            break;
        }""",
        )
        s = replace(
            s,
            "qboolean Com_AddStartupCommands( void ) {",
            """qboolean Com_DirectStart(void) {
    for (int i = 0; i < com_numConsoleLines; ++i) {
        Cmd_TokenizeString(com_consoleLines[i]);
        const char *cmd = Cmd_Argv(0);
        if (!Q_stricmp(cmd, "map") || !Q_stricmp(cmd, "gamemap") ||
            !Q_stricmp(cmd, "loadgame") || !Q_stricmp(cmd, "cinematic") ||
            !Q_stricmp(cmd, "demo"))
            return qtrue;
    }
    return qfalse;
}

qboolean Com_AddStartupCommands( void ) {""",
        )
    if path == "qcommon/cl_ui.cpp":
        s = region(
            s,
            "void UI_DrawTitleBackground( void ) {",
            'extern "C" char sv_worldmapName[];',
            '#include "startup.inc"',
        )
        s = replace(
            s,
            "case 6:\n\tcase 100:\n\t\tUI_PushMenu( s_mainmenuname );",
            """case 4:
    case 5:
        if (PlayStartupLogo(intro_stage.stage)) return;
        break;
    case 6:
    case 100:
        ShowStartupMenu();""",
        )
        s = replace(
            s,
            "void UI_StartIntro_f( void ) {",
            "void UI_StartIntro_f( void ) {\n    title_pending = true;",
        )
        s = replace(
            s,
            "FS_FreeFileList( filelist );\n\tuWinMan.CreateMenus();",
            "FS_FreeFileList( filelist );\n    LoadStartupMenus();\n    uWinMan.CreateMenus();",
        )
        s = replace(
            s,
            'if ( !developer->integer ) {\n\t\tCbuf_AddText( "dointro',
            'if ( Com_DirectStart() ) {\n\t\tSetIntroStage(-1);\n\t} else if ( !developer->integer ) {\n\t\tCbuf_AddText( "dointro',
        )
    if path == "fgame/entity.cpp":
        # Archive passes model.c_str(). Replacing model invalidates that input.
        s = replace(
            s,
            'else if ( strstr( mdl, ".spr" ) )',
            'else if ( strstr( temp.c_str(), ".spr" ) )',
        )
    return s


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--source", type=Path, default=ROOT / ".local/upstream")
    p.add_argument("--automation", action="store_true")
    args = p.parse_args()
    patches = {}
    if args.automation:
        from automation_overlay import HOOKS

        patches = HOOKS.copy()
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        stage_sources(args.source, stage, True)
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
            if rel == "win32/win_snd.c":
                write(args.out / "audio_policy.inc", policy(text).encode("latin1"))
            text = widescreen(rel, adapt(rel, text), replace)
            text = renderer(rel, text, replace, region)
            for anchor, hook in patches.pop(rel, ()):
                text = replace(text, anchor, anchor + "\n" + hook)
            write(args.out / rel, text.encode("latin1"))
        if patches:
            raise ValueError(f"Missing automation sources: {sorted(patches)}")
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
