"""Carve the original sound policy out of the pinned DirectSound/Miles host."""

# Inclusive, one-based lines in win32/win_snd.c at the locked reconstruction.
# Emit #line to put debugger frames back in the corresponding recovered file.
REGIONS = (
    (10, 12, "#define MAX_MILES_CHANNELS"),
    (120, 183, "#define PROVIDER_NONE"),
    (185, 208, "milesProvider_t s_milesProvider"),
    (209, 223, ""),
    (305, 318, "qboolean S_NeedFullRestart"),
    (419, 494, "__inline void S_MILES_ReleaseMP3Memory"),
    (683, 730, "void S_MILES_PauseSounds"),
    (749, 1027, "int S_MILES_PickChannel"),
    (1207, 1447, "void MUSIC_LoadSoundtrack_f"),
    (1706, 2520, "qboolean S_MILES_Play_LoadedMP3"),
)


def policy(text):
    lines = text.splitlines(keepends=True)

    def block(start, end, marker):
        body = "".join(lines[start - 1 : end])
        if marker and not body.lstrip().startswith(marker):
            raise ValueError(
                f"Unexpected audio policy near line {start}: {body[:55]!r}"
            )
        return f'#line {start} "win32/win_snd.c"\n' + body + "\n"

    code = "".join(block(*region) for region in REGIONS)
    code += "static void init_sound_cvars(void) {\n"
    code += block(2541, 2550, "setup_MILES_sound_interface")
    code += "}\nstatic void register_sound_commands(void) {\n"
    code += block(2625, 2635, "Cmd_AddCommand")
    code += "}\n"
    # Keep sample selection, occlusion, distance, voice, mood and fade policy.
    # Device functions receive bounded samples instead of guessing a WAV size.
    changes = {
        "HINSTANCE s_milesLibrary;": "",
        "listener_number = entityNum;": "listener_number = entityNum;\n    SetListenerAxis(axis);",
        "__inline void S_MILES_ReleaseMP3Memory": "void S_MILES_ReleaseMP3Memory",
        "AIL_set_3D_sample_file( handle, sfx->data )": "AttachEffect(handle, sfx)",
        "AIL_set_3D_sample_file( ch->handle, lp->sfx->data )": "AttachEffect(ch->handle, lp->sfx)",
        "s = &music_songs[ song ];": "s = &music_songs[ song ];\n"
        "            if (!s->sfx || !s->sfx->data) return qfalse;",
        "s = &music_songs[ MUSIC_FindSong( MusicMood_NumToName( music_fallback_mood ) ) ];": "int fallback = MUSIC_FindSong(MusicMood_NumToName(music_fallback_mood));\n"
        "            s = fallback < 0 ? NULL : &music_songs[fallback];",
        "s->fadetime * 1000.0 + current": "(s ? s->fadetime : 0) * 1000.0 + current",
        "S_MILES_GetMasterVolume() / s_lastMasterVolume": "S_MILES_GetMasterVolume() / (s_lastMasterVolume > 0 ? s_lastMasterVolume : 1)",
    }
    for old, new in changes.items():
        if code.count(old) != 1:
            raise ValueError(f"Stale audio boundary: {old}")
        code = code.replace(old, new)
    return code
