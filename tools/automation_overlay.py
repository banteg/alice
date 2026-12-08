"""Test hooks inserted only in the separate ALICE_AUTOMATION build.

Each anchor must occur exactly once in its staged source. Observations go
straight to stdout. Scene and exit probes require explicit test commands.
"""

HOOKS = {
    "common/uilabel.cpp": [
        (
            "if (DiagramTitle(this, caption)) {",
            r"""            printf("DIAGRAM x=%d y=%d title=%s\n",
                (int)m_frame.pos.x, (int)m_frame.pos.y, caption.c_str());""",
        ),
    ],
    "common/uibindbutton.cpp": [
        (
            "str text(label);",
            r"""            printf("BIND command=[%s] label=[%s]\n", m_bindCommand.c_str(), text.c_str());""",
        ),
    ],
    "common/uiwindowmanager.cpp": [
        (
            "m_activeControl = control;",
            r"""        printf("MENU focus=%d kind=%s group=%s link=%s title=%s\n",
                control->getOrderNumber(), control->getClassname(), control->m_groupId.c_str(),
                control->m_cvarName.c_str(), control->getTitle());""",
        ),
    ],
    "common/menumanager.cpp": [
        (
            'menu->PostEvent( new Event( "showmenu" ), delay );',
            r"""            printf("MENU return=%s\n", menu->m_name.c_str());""",
        ),
    ],
    "qcommon/cl_cin.c": [
        (
            "Sys_EndStreamedFile( cin->iFile );",
            r"""    printf("ROQ end frames=%ld fps=%d bytes=%ld size=%ld\n",
        cin->numQuads, (int)cin->roqFPS, cin->RoQPlayed, cin->ROQSize);""",
        ),
    ],
    "qcommon/cl_ui.cpp": [
        (
            "menuManager.ForceMenu( name );",
            r"""        if (menuManager.CurrentMenu() && menuManager.CurrentMenu()->m_name == str(name))
            printf("MENU forced=%s\n", name);""",
        ),
    ],
    "fgame/actor.cpp": [
        (
            "currentState = currentState->Evaluate( *this, &conditionals );",
            r"""        if (currentState && laststate != currentState &&
            (!strcmp(model.c_str(), "models/c_queen1.tik") ||
             !strcmp(model.c_str(), "models/c_q2_body.tik")))
            printf("QUEEN time=%d entity=%d model=%s state=%s health=%.3f\n",
                level.inttime, entnum, model.c_str(), currentState->getName(), health);""",
        ),
    ],
    "common/uifakkloadgameclass.cpp": [
        (
            "datestr = GetItem( index )->getListItemString( 2 );",
            r"""                printf("SAVE_DATE index=%d slot=%s utc=%s\n", index,
                    GetItem( index )->getListItemString( 3 ).c_str(), datestr.c_str());""",
        ),
    ],
    "common/uiwidget3d.cpp": [
        (
            "ent.surfaces[surfnum] &= ~MDL_SURFACE_SKINOFFSET_BIT0;\n\t}",
            r"""    printf("BLINK time=%u closed=%d\n", blinkTime,
        (ent.surfaces[surfnum] & MDL_SURFACE_SKINOFFSET_BIT0) != 0);""",
        ),
    ],
    "common/uiwidget.cpp": [
        (
            f"setFrame( UIRect2D( UIPoint2D( {coords} ), m_frame.size ) );",
            r"""        printf("MOTION time=%d dir=%d frac=%.6f x=%.3f y=%.3f\n",
            uii.realtime, m_direction, frac, m_frame.pos.x, m_frame.pos.y);""",
        )
        for coords in ("m_frame.pos.x, 480.0f - step", "640.0f - step, m_frame.pos.y")
    ],
    "renderer/tr_cmds.c": [
        (
            "if ( !r_skipBackEnd->integer ) {",
            """        extern int SkipDriveDraw(void);
        if (runPerformanceCounters && SkipDriveDraw()) return;""",
        ),
    ],
    "renderer/tr_image.c": [
        (
            "qglTexParameterf( GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, glWrapClampMode );",
            r"""    if (!strcmp(name, "*fog") || !strcmp(name, "*scratch") ||
        !strcmp(name, "*lightmap0") || !strcmp(name, "gfx/2d/proj_lobe.tga") ||
        (width == 1536 && height == 32)) {
        GLint s, t, w, h, filter;
        glGetTexParameteriv(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, &s);
        glGetTexParameteriv(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, &t);
        glGetTexParameteriv(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, &filter);
        glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_WIDTH, &w);
        glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_HEIGHT, &h);
        extern float BoundAnisotropy(void);
        printf("TEXTURE %s wrap=%x,%x size=%dx%d filter=%x anisotropy=%.2f\n",
            name, s, t, w, h, filter, BoundAnisotropy());
    }""",
        ),
    ],
    "cgame/cg_view.c": [
        (
            "cg.refdef.fov_y = fov_y;",
            r"""    {
        static cvar_t *trace;
        if (!trace) trace = cgi.Cvar_Get("test_traceFov", "0", 0);
        if (trace->integer)
            printf("FOV time=%d cinematic=%d bars=%d source=%.6f x=%.6f y=%.6f\n",
                cg.time, cg.snap->ps.stats[STAT_CINEMATIC] & 1,
                cg.snap->ps.stats[STAT_LETTERBOX], cg.camera_fov, fov_x, fov_y);
    }""",
        ),
    ],
    "cgame/cg_commands.cpp": [
        (
            "ent.hModel = cgi.R_RegisterModel( p->modelname.c_str() );",
            r"""            static int reportedRatio;
            if (!reportedRatio) {
                printf("PARTICLES distance=%g\n", cg_particledistanceratio->value);
                reportedRatio = 1;
            }""",
        ),
    ],
    "renderer/tr_light.c": [
        (
            "R_SetupEntityLightingGrid( ent, lightOrigin );",
            r"""        static int probed;
        if (!probed) {
            vec3_t point;
            cvar_t *query = ri.Cvar_Get("test_lightGrid", "", 0);
            probed = 1;
            if (sscanf(query->string, "%f,%f,%f", point, point+1, point+2) == 3) {
                trRefEntity_t probe = {0};
                R_SetupEntityLightingGrid(&probe, point);
                printf("LIGHT probe ambient=%.2f,%.2f,%.2f\n",
                    probe.ambientLight[0], probe.ambientLight[1], probe.ambientLight[2]);
            }
        }""",
        ),
        (
            "tr.world->lightGridInverseSize, lightOrigin);",
            r"""    if (cell.fallback) {
        static int reported;
        if (reported++ < 4)
            printf("LIGHT grid-nearest %.1f %.1f %.1f rgb=%d,%d,%d\n",
                lightOrigin[0], lightOrigin[1], lightOrigin[2],
                cell.samples[0].data[0], cell.samples[0].data[1], cell.samples[0].data[2]);
    }""",
        ),
    ],
    "renderer/tr_sphere_shade.cpp": [
        (
            "R_Sphere_NormalizeColors();",
            r"""    if (backEnd.refdef.num_dlights) {
        static int seen[2];
        int nearLight = backEnd.numSphereDlights != 0;
        if (seen[nearLight]++ < 2)
            printf("LIGHT sphere near=%d exact=%d path=%s\n",
                backEnd.numSphereDlights, backEnd.sphereExactDlights,
                backEnd.sphereLightFunc == RB_Light_Sphere ? "regular" : "dynamic");
    }""",
        ),
    ],
    "qcommon/alias.c": [
        (
            "if ( random_weight < weight ) {",
            r"""            if (number_of_aliases > 1)
                printf("ALIAS %s %s\n", alias, list->sorted_list[min_index + i]->real_name);""",
        ),
    ],
    "qcommon/files.c": [
        ('#include "disk.h"', "#include <SDL3/SDL_stdinc.h>"),
        ("#include <errno.h>", "#include <SDL3/SDL_timer.h>"),
        (
            "int\t\t\tmemorySize;",
            "    Uint64 saveStart;\n    unsigned writes, seeks;\n    FILE *reference;",
        ),
        ('#include "save_io.inc"', '#include "save_probe.inc"'),
        (
            "fsh[f].memoryFile = fsh[f].handleFiles.file.o && AliceBufferArchive(filename);",
            """    if (fsh[f].memoryFile) {
        fsh[f].saveStart = SDL_GetTicksNS();
        if (Cvar_VariableIntegerValue("test_directSave")) {
            fsh[f].memoryFile = 0;
        } else if (Cvar_VariableIntegerValue("test_compareSave")) {
            fsh[f].reference = tmpfile();
            if (!fsh[f].reference) Com_Error(ERR_FATAL, "Cannot open save reference");
        }
    }""",
        ),
        (
            "if ( fsh[h].memoryFile == 1 ) {",
            """        ++fsh[h].writes;
        if (fsh[h].reference && fwrite(buffer, 1, len, fsh[h].reference) != (size_t)len)
            Com_Error(ERR_FATAL, "Reference save write failed");""",
        ),
        (
            "f = FS_FileForHandle(h);\n\t\tbuf = (byte *)buffer;",
            "        ++fsh[h].writes;",
        ),
        (
            'Com_Error( ERR_FATAL, "Bad origin in FS_Seek\\n" );\n\t\tbreak;\n\t}',
            """    ++fsh[f].seeks;
    if (fsh[f].reference && fseek(fsh[f].reference, offset, _origin))
        Com_Error(ERR_FATAL, "Reference save seek failed");""",
        ),
        (
            "void FS_FCloseFile( fileHandle_t f ) {",
            """    const Uint64 start = fsh[f].saveStart;
    const unsigned writes = fsh[f].writes, seeks = fsh[f].seeks;
    if (start) CheckArchiveBytes(&fsh[f]);""",
        ),
        *[
            (
                anchor,
                f'    if (start) printf("SAVE_IO mode={mode} writes=%u seeks=%u ns=%llu\\n", writes, seeks, (unsigned long long)(SDL_GetTicksNS() - start));',
            )
            for mode, anchor in (
                ("buffer", "if (fclose(fsh[f].handleFiles.file.o)) ok = 0;"),
                ("direct", "fclose (fsh[f].handleFiles.file.o);"),
            )
        ],
        (
            "FS_FOpenFileRead( Cmd_Argv( 1 ), &f, qfalse, qfalse );",
            r"""    if (f) {
        byte chunk[8192];
        unsigned int checksum = 0;
        int length = 0, count;
        while ((count = FS_Read(chunk, sizeof(chunk), f)) > 0) {
            checksum = SDL_crc32(checksum, chunk, count);
            length += count;
        }
        printf("TOUCH %s %d %08x\n", Cmd_Argv(1), length, checksum);
    }""",
        ),
    ],
    "fgame/behavior.cpp": [
        (
            "//seek.SetDir( self.movedir );\n\n\tseek.SetMaxSpeed( self.movespeed );\n\tseek.Evaluate( self );",
            r"""    if (!strcmp(self.model.c_str(), "models/alice.tik"))
        printf("TURN time=%d speed=%.4f yaw=%.4f offset=%.4f\n",
               level.inttime, self.movespeed, self.angles[YAW], seek.steeringforce[YAW]);""",
        ),
    ],
    "fgame/g_phys.cpp": [
        (
            "move = AlicePusherStep(*part, level.frametime);",
            r"""        if (move.z && !strncmp(part->TargetName(), "flusher", 7))
            printf("PLATFORM time=%d name=%s z=%.3f raw=%.3f step=%.3f\n",
                   level.inttime, part->TargetName(), part->origin.z,
                   part->velocity.z * level.frametime, move.z);""",
        ),
    ],
    "fgame/gamecmds.cpp": [
        ('#include "game.h"', '#include "animate.h"\n#include "scene_probe.inc"'),
        ('#include "gamecmds.h"', '#include "trigger.h"'),
        (
            "ent = &g_entities[0];",
            r"""        if (!Q_stricmp(gi.argv(0), "test_camera") && ent->entity) {
            TestSceneCamera(*ent->entity);
            return qtrue;
        }
        if (!Q_stricmp(gi.argv(0), "test_platform") && gi.argc() == 2 && ent->entity) {
            Entity *platform = G_FindTarget(NULL, gi.argv(1));
            if (!platform || strncmp(platform->TargetName(), "flusher", 7))
                gi.Error(ERR_DROP, "Missing flusher platform");
            Vector top = platform->origin;
            top.z += platform->mins.z + 18;
            ent->entity->velocity = vec_zero;
            ent->entity->setOrigin(top);
            printf("PROBE platform name=%s id=%d z=%.3f\n",
                   platform->TargetName(), platform->entnum, top.z);
            return qtrue;
        }
        if (!Q_stricmp(gi.argv(0), "test_exit") && gi.argc() == 2 && ent->entity) {
            Entity *exit = NULL;
            while ((exit = G_FindClass(exit, "trigger_changelevel")) != NULL) {
                if (exit->model != gi.argv(1)) continue;
                printf("PROBE effect source=%s model=%s\n", level.mapname.c_str(), exit->model.c_str());
                Event *effect = new Event(EV_Trigger_Effect);
                effect->AddEntity(ent->entity);
                exit->ProcessEvent(effect);
                return qtrue;
            }
            gi.Error(ERR_DROP, "Missing changelevel trigger %s", gi.argv(1));
        }""",
        ),
    ],
    "fgame/globalcmd.cpp": [
        (
            "void CThread::MapEvent( Event *ev ) {",
            r"""    printf("SCRIPT map source=%s target=%s\n",
            level.mapname.c_str(), ev->GetString(1));""",
        ),
    ],
    "fgame/dialog.cpp": [
        (
            "BreakingEffect( Vector( 0, 0, 100 ), world );",
            r"""    printf("WALL_BREAK time=%d entity=%d model=%s thread=%s eyebeam=%d\n",
        level.inttime, entnum, model.c_str(), killThread.c_str(),
        ev->NumArgs() >= 9 && ev->GetInteger(9) == MOD_EYEBEAM);""",
        ),
    ],
    "fgame/level.cpp": [
        (
            "level.dead_time_end = level.time + time;",
            "    int delayed = 0, frozen = 0;",
        ),
        ("event->time += time;", "            ++delayed;"),
        (
            "animate->PostEvent( EV_EndDeadTime_Legs, 0 );",
            "                ++frozen;",
        ),
        (
            "animate->PostEvent( EV_EndDeadTime_Torso, 0 );\n\t\t\t}\n\t\t}\n\t}",
            r"""    printf("DEAD_TIME time=%d seconds=%.3f events=%d animations=%d\n",
        level.inttime, time, delayed, frozen);""",
        ),
    ],
    "fgame/misc.cpp": [
        (
            'warning( "Start", "Null game script" );\n\t\t}',
            r"""        else {
            printf("USE_OBJECT time=%d entity=%d model=%s thread=%s\n",
                level.inttime, entnum, model.c_str(), move_thread.c_str());
        }""",
        ),
        (
            'if ( !ExecuteThread( stop_thread ) ) {\n\t\t\t\twarning( "Stop", "Null game script" );\n\t\t\t}',
            r"""            else {
                printf("USE_OBJECT time=%d entity=%d model=%s thread=%s\n",
                    level.inttime, entnum, model.c_str(), stop_thread.c_str());
            }""",
        ),
    ],
    "fgame/mover.cpp": [
        (
            "setOrigin( finaldest );",
            r"""        if (!strcmp(TargetName(), "water"))
            printf("WATER time=%d model=%s z=%.3f\n",
                   level.inttime, model.c_str(), origin.z);""",
        ),
    ],
    "fgame/trigger.cpp": [
        (
            "Director.PlayerNotReady();",
            r"""    printf("CHANGELEVEL source=%s model=%s time=%d\n",
            level.mapname.c_str(), model.c_str(), level.inttime);""",
        ),
        (
            "void Trigger::StartThread( Event *ev ) {\n\tif ( thread.length() ) {",
            r"""        printf("TRIGGER time=%d entity=%d model=%s thread=%s\n",
            level.inttime, entnum, model.c_str(), thread.c_str());""",
        ),
    ],
    "fgame/sentient.cpp": [
        (
            "health -= damage;",
            r"""    printf("DAMAGE time=%d entity=%d model=%s amount=%.3f health=%.3f\n",
            level.inttime, entnum, model.c_str(), damage, health);""",
        ),
    ],
    "fgame/player.cpp": [
        (
            "void Player::SetChessPuzzle( Event *ev ) {",
            r"""    printf("CHESS time=%d active=%d\n", level.inttime, !!ev->GetInteger(1));""",
        ),
        (
            "air_finished = level.time + 5.0 + mock_turtle_shell * 15.0;",
            r"""    if (waterlevel == 3 && mock_turtle_shell)
        printf("AIR time=%d until=%.0f\n", level.inttime, air_finished * 1000);""",
        ),
        (
            "void Player::FullStats( Event *ev ) {\n\tmana = max_mana;\n\thealth = max_health;",
            r"""    printf("FULL_STATS time=%d health=%d mana=%d\n",
            level.inttime, (int)health, (int)mana);""",
        ),
        (
            "last_ucmd = *current_ucmd;",
            r"""    printf("CONTROL time=%d move=%d,%d,%d angles=%d,%d,%d buttons=%u\n",
            last_ucmd.serverTime, last_ucmd.forwardmove, last_ucmd.rightmove,
            last_ucmd.upmove, last_ucmd.angles[0], last_ucmd.angles[1],
            last_ucmd.angles[2], (unsigned)last_ucmd.buttons);""",
        ),
    ],
    "fgame/g_main.cpp": [
        (
            "level.nextmap = map;",
            r"""    printf("EXIT request source=%s target=%s time=%d\n",
            level.mapname.c_str(), level.nextmap.c_str(), level.inttime);""",
        ),
        (
            r"""Com_sprintf( command, sizeof( command ), "gamemap \"%s\"\n", level.nextmap.c_str() );""",
            r"""    printf("EXIT commit source=%s target=%s time=%d\n",
            level.mapname.c_str(), level.nextmap.c_str(), level.inttime);""",
        ),
    ],
    "qcommon/cl_parse.c": [
        ('#include "client.h"', '#include "bg_public.h"'),
        (
            "cl.snap = newSnap;",
            r"""    if (clc.demoplaying) {
        const playerState_t *ps = &cl.snap.ps;
        printf("TRAIL seq=%d time=%d command=%d origin=%.9g,%.9g,%.9g "
               "velocity=%.9g,%.9g,%.9g angles=%.9g,%.9g,%.9g "
               "ground=%d cinematic=%d health=%d mana=%d\n",
               cl.snap.messageNum, cl.snap.serverTime, ps->commandTime,
               ps->origin[0], ps->origin[1], ps->origin[2],
               ps->velocity[0], ps->velocity[1], ps->velocity[2],
               ps->viewangles[0], ps->viewangles[1], ps->viewangles[2],
               ps->groundEntityNum, ps->stats[STAT_CINEMATIC],
               ps->stats[STAT_HEALTH], ps->stats[STAT_MANA]);
    }""",
        ),
    ],
}
