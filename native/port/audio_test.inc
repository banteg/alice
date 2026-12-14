// Automation only. Exercise the actual channel policy and SDL mixer without
// opening an audio device, loading a map or requiring any retail samples.
#include "cm_local.h"

#define AUDIO_CHECK(test) do { \
    if (!(test)) { fprintf(stderr, "Audio check failed at %d: %s\n", __LINE__, #test); return 1; } \
} while (0)

static bool CheckStereo(int side) {
    Sint16 stereo[2048 * 2];
    if (MIX_Generate(mixer, stereo, sizeof(stereo)) < 0) return false;
    double left = 0, right = 0;
    // Skip the transition from the last pan.
    for (int i = 512; i < 2048; ++i) {
        left += abs(stereo[2 * i]);
        right += abs(stereo[2 * i + 1]);
    }
    if (left + right < 1000) return false;
    if (side == 0) return fabs(left - right) < 0.01 * (left + right);
    return side < 0 ? left > 10 * right : right > 10 * left;
}

static void TestVolume(float volume) {
    s_volume->value = volume;
    s_volume->modified = qtrue;
    S_MILES_Update();
}

int AudioVectors(void) {
    static Sint16 wave[48000 * 5];
    const SDL_AudioSpec spec = {SDL_AUDIO_S16, 2, 48000};
    AUDIO_CHECK(MIX_Init());
    mixer = MIX_CreateMixer(&spec);
    AUDIO_CHECK(mixer);
    for (int i = 0; i < MAX_MILES_CHANNELS; ++i) {
        voices[i].track = MIX_CreateTrack(mixer);
        AUDIO_CHECK(voices[i].track);
        s_milesChannels[i].handle = &voices[i];
    }
    s_milesProvider.listener = &listener;
    static cmodel_t world;
    cm.cmodels = &world;
    cm.numSubModels = 1;
    static cvar_t off, pause, master = {.value = 1}, separation = {.value = 0.3f};
    paused = &pause;
    s_volume = &master;
    s_separation = &separation;
    s_speaker_type = s_reverb = s_show_cpu = s_show_num_active_sounds = &off;
    s_show_sounds = s_show_sounds_really_playing = &off;
    s_soundStarted = 1;
    music_currentsong = -1;
    for (int i = 0; i < SDL_arraysize(wave); ++i)
        wave[i] = (Sint16)(4000 * sin(i * M_PI / 40));
    sfx_t *fx = &s_knownSfx[1];
    *fx = (sfx_t){.width = 2, .soundLength = SDL_arraysize(wave), .pcm_rate = 48000,
                  .duration = 5000, .encoded_bytes = sizeof(wave), .data = wave,
                  .soundName = "tone.wav", .info_index = 1};
    sfx_infos[1] = (sfxinfo_t){.loopstart = -1, .mindist = 20, .volume = 1, .maxnumber = 8};
    vec3_t angles = {0}, axis[3], origin = {0}, src = {0, -10, 0}, far = {0, -2000, 0};
    HSAMPLE h = voices;
    S_MILES_StartSound(src, ENTITYNUM_NONE, 0, 1, 0.5f, 20);
    AnglesToAxis(angles, axis);
    S_MILES_Respatialize(0, origin, axis);
    AUDIO_CHECK(CheckStereo(1));
    angles[YAW] = 180;
    AnglesToAxis(angles, axis);
    S_MILES_Respatialize(0, origin, axis);
    AUDIO_CHECK(CheckStereo(-1));
    float gain = MIX_GetTrackGain(h->track);
    AUDIO_CHECK(gain > 0.48f && gain <= 0.5f);
    AIL_set_3D_sample_obstruction(h, 0.5f);
    AUDIO_CHECK(MIX_GetTrackGain(h->track) == gain * 0.5f);
    cl.serverTime = 1000;
    S_MILES_Respatialize(0, origin, axis); // An empty world returns a clear trace.
    AUDIO_CHECK(!h->obstruction && MIX_GetTrackGain(h->track) == gain);
    TestVolume(0);
    AUDIO_CHECK(MIX_GetTrackGain(h->track) == 0);
    TestVolume(1);
    AUDIO_CHECK(MIX_GetTrackGain(h->track) == gain);
    pause.integer = 1;
    TestVolume(0.5f);
    AUDIO_CHECK(MIX_TrackPaused(h->track) && MIX_GetTrackGain(h->track) < gain);
    pause.integer = 0;
    S_MILES_Update();
    AUDIO_CHECK(!MIX_TrackPaused(h->track) && CheckStereo(-1));
    TestVolume(1);
    S_FadeSound(1000);
    cls.realtime += 1000;
    S_MILES_Update();
    AUDIO_CHECK(MIX_GetTrackGain(h->track) == 0);
    S_FadeSound(0);
    S_MILES_Update();
    AUDIO_CHECK(MIX_GetTrackGain(h->track) == gain);
    AIL_end_sample(h);
    TestVolume(0);
    S_MILES_StartSound(src, ENTITYNUM_NONE, 0, 1, 0.25f, 20);
    S_MILES_Respatialize(0, origin, axis);
    AUDIO_CHECK(MIX_TrackPlaying(h->track) && MIX_GetTrackGain(h->track) == 0);
    TestVolume(1);
    AUDIO_CHECK(fabs(MIX_GetTrackGain(h->track) - 0.25f) < 0.01f);
    AIL_end_sample(h);

    // A camera cut changes all three axes. Compare channel output for a
    // synthetic mono effect and the separate dialog pan path at each heading.
    HSAMPLE dialog = &voices[MAX_MILES_CHANNELS];
    dialog->track = MIX_CreateTrack(mixer);
    AUDIO_CHECK(dialog->track && AttachEffect(dialog, fx));
    dialog->spatial = false;
    s_dialogChannels[0] = (dialogChannel_t){.handle = dialog, .entnum = 1,
                                            .min_dist = 20, .volume = 1};
    for (int yaw = 0; yaw < 360; yaw += 45) {
        VectorSet(angles, 25, yaw, -15);
        AnglesToAxis(angles, axis);
        for (int side = -1; side <= 1; ++side) {
            vec3_t point;
            VectorScale(axis[side != 0], side ? -10 * side : 10, point);
            S_MILES_StartSound(point, ENTITYNUM_NONE, 0, 1, 1, 20);
            S_MILES_Respatialize(0, origin, axis);
            AUDIO_CHECK(CheckStereo(side));
            AIL_end_sample(h);
            VectorCopy(point, s_entities[1].origin);
            s_dialogChannels[0].state = 1;
            S_MILES_Respatialize(0, origin, axis);
            AUDIO_CHECK(CheckStereo(side));
            AIL_end_sample(dialog);
        }
    }

    S_MILES_ResetLoopingSounds();
    for (int i = 0; i < MAX_LOOP_SOUNDS; ++i) {
        s_knownSfx[i + 2] = *fx;
        S_MILES_ClearLoopingSounds();
        S_MILES_AddLoopingSound(far, origin, i + 2, 1, 20);
        S_MILES_Respatialize(0, origin, axis);
        S_MILES_Update();
    }
    S_MILES_ClearLoopingSounds();
    S_MILES_Respatialize(0, far, axis);
    AUDIO_CHECK(!MIX_TrackPlaying(h->track));
    S_MILES_Update();
    for (int i = 0; i < MAX_LOOP_SOUNDS; ++i)
        AUDIO_CHECK(!s_milesLoopSounds[i].sfx);
    for (int emitters = 2; emitters >= 0; --emitters) {
        S_MILES_ClearLoopingSounds();
        for (int i = 0; i < emitters; ++i)
            S_MILES_AddLoopingSound(src, origin, 1, 0.25f, 20);
        S_MILES_Respatialize(0, origin, axis);
        AUDIO_CHECK(MIX_TrackPlaying(h->track) == (emitters > 0));
        S_MILES_Update();
        AUDIO_CHECK(MIX_TrackPlaying(h->track) == (emitters > 0));
        if (emitters) AUDIO_CHECK(fabs(MIX_GetTrackGain(h->track) - 0.25f * emitters) < 0.01f);
    }
    MIX_DestroyMixer(mixer);
    MIX_Quit();
    return 0;
}
#undef AUDIO_CHECK
