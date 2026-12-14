// Translate the sample calls used by the recovered channel and music policy
// to SDL3_mixer. No Miles or DirectSound code runs on the native host.
#include "q_shared.h"
#include "client.h"
#include "cdapfn.h"
#include "snd_local.h"
#include "bg_public.h"
#include "host.h"
#include "disk.h"
#include <SDL3_mixer/SDL_mixer.h>
#ifdef __EMSCRIPTEN__
#include "stream.h"
#include "music.h"
#endif

struct _SAMPLE {
    MIX_Track *track;
    vec3_t origin, velocity;
    float minimum, maximum, obstruction, volume, pan;
    Sint64 start, loop_start, loop_end, frames;
    int frame_size, rate, loops;
    bool spatial, dialogue;
#ifdef ALICE_AUTOMATION
    char sound[MAX_QPATH];
#endif
};

static MIX_Mixer *mixer;
static struct _SAMPLE listener;
static vec3_t right_axis;
static unsigned effects, music, speech, movies;
static FILE *dump;
static uint32_t written;
const char *audio_path;

static void SetListenerAxis(vec3_t axis[3]) {
    // axis[1] points left. Transform its negative like the emitter (-x,z,-y).
    VectorSet(right_axis, axis[1][0], -axis[1][2], axis[1][1]);
}

static void position(HSAMPLE h) {
    if (!h || !h->track) return;
    float gain = h->volume, pan = h->pan;
    if (h->spatial) {
        vec3_t delta;
        VectorSubtract(h->origin, listener.origin, delta);
        float d = VectorNormalize(delta);
        if (h->maximum > 0 && d >= h->maximum) gain = 0;
        else if (h->minimum > 0 && d > h->minimum) gain *= h->minimum / d;
        gain *= 1 - h->obstruction;
        pan = SDL_clamp(DotProduct(delta, right_axis), -1, 1);
        float speed = DotProduct(delta, h->velocity);
        MIX_SetTrackFrequencyRatio(h->track, 343.0f / SDL_clamp(343.0f + speed, 171.5f, 686.0f));
    }
    MIX_StereoGains stereo = {1 - SDL_max(pan, 0), 1 + SDL_min(pan, 0)};
    MIX_SetTrackStereo(h->track, &stereo);
    MIX_SetTrackGain(h->track, SDL_clamp(gain, 0, 1));
}

static void AIL_init_sample(HSAMPLE h) {
    MIX_Track *track = h->track;
    MIX_StopTrack(track, 0);
    MIX_SetTrackAudio(track, NULL);
    *h = (struct _SAMPLE){.track = track, .volume = 1};
    MIX_SetTrackFrequencyRatio(track, 1);
}

static int AIL_set_named_sample_file(HSAMPLE h, const char *name, void *data, int size, int block) {
    if (!h || !data || size <= 0) return 0;
#ifdef __EMSCRIPTEN__
    if (StreamedMedia()) {
        SDL_AudioSpec format;
        if (!StreamMusic(h->track, data, size, &format, &h->frames)) {
            Com_Printf("Audio decode failed for %s: %s\n", name, SDL_GetError());
            return 0;
        }
        h->frame_size = SDL_AUDIO_FRAMESIZE(format);
        h->rate = format.freq;
        return 1;
    }
#endif
    SDL_IOStream *source = SDL_IOFromConstMem(data, size);
    if (!source) return 0;
    // The mixer owns a copy, independent of the engine's level cache lifetime.
    MIX_Audio *clip = MIX_LoadAudio_IO(mixer, source, false, true);
    if (!clip) {
        Com_Printf("Audio decode failed for %s: %s\n", name, SDL_GetError());
        return 0;
    }
    SDL_AudioSpec spec;
    bool ok = MIX_GetAudioFormat(clip, &spec) && MIX_SetTrackAudio(h->track, clip);
    if (ok) {
        h->frame_size = SDL_AUDIO_FRAMESIZE(spec);
        h->rate = spec.freq;
        h->frames = MIX_GetAudioDuration(clip);
    }
    MIX_DestroyAudio(clip);
    return ok;
}

static int AttachEffect(HSAMPLE h, sfx_t *sfx) {
    AIL_init_sample(h);
    h->spatial = true;
    // The game already parsed the RIFF chunks and may have resampled to
    // 8-bit PCM. The original container can have trailing metadata chunks.
    if (sfx->pcm_rate <= 0 || sfx->pcm_start < 0 || sfx->pcm_start > sfx->encoded_bytes ||
        (sfx->width != 1 && sfx->width != 2) || sfx->soundLength <= 0 ||
        sfx->soundLength > (sfx->encoded_bytes - sfx->pcm_start) / sfx->width)
        return 0;
    SDL_AudioSpec spec = {sfx->width == 1 ? SDL_AUDIO_U8 : SDL_AUDIO_S16LE, 1, sfx->pcm_rate};
    const byte *pcm = (const byte *)sfx->data + sfx->pcm_start;
    MIX_Audio *clip = MIX_LoadRawAudio(mixer, pcm, sfx->soundLength * sfx->width, &spec);
    if (!clip) return 0;
    h->frame_size = sfx->width;
    h->rate = spec.freq;
    h->frames = sfx->soundLength;
    h->dialogue = strstr(sfx->soundName, "/vo/") != NULL;
#ifdef ALICE_AUTOMATION
    SDL_strlcpy(h->sound, sfx->soundName, sizeof(h->sound));
    static unsigned seenWidths;
    if (!(seenWidths & (1u << sfx->width))) {
        printf("PCM bits=%d rate=%d sound=%s\n", sfx->width * 8, sfx->pcm_rate, h->sound);
        seenWidths |= 1u << sfx->width;
    }
#endif
    bool ok = MIX_SetTrackAudio(h->track, clip);
    MIX_DestroyAudio(clip);
    return ok;
}

static void AIL_end_sample(HSAMPLE h) { if (h) MIX_StopTrack(h->track, 0); }
static void AIL_stop_sample(HSAMPLE h) { if (h) MIX_PauseTrack(h->track); }
static int AIL_sample_status(HSAMPLE h) {
    if (!h) return SMP_FREE;
    if (MIX_TrackPaused(h->track)) return SMP_STOPPED;
    return MIX_TrackPlaying(h->track) ? SMP_PLAYING : SMP_DONE;
}
static void AIL_set_sample_loop_count(HSAMPLE h, int count) { h->loops = count - 1; }
static int AIL_sample_playback_rate(HSAMPLE h) { return h->rate; }
static int AIL_sample_granularity(HSAMPLE h) { return h->frame_size; }
static void AIL_set_sample_position(HSAMPLE h, int bytes) {
    h->start = SDL_max(0, bytes) / SDL_max(h->frame_size, 1);
}
static void AIL_set_sample_ms_position(HSAMPLE h, int ms) {
    h->start = MIX_TrackMSToFrames(h->track, ms);
}
static void AIL_sample_ms_position(HSAMPLE h, int *total, int *now) {
    if (total) *total = (int)MIX_TrackFramesToMS(h->track, h->frames);
    if (now) *now = (int)MIX_TrackFramesToMS(h->track, MIX_GetTrackPlaybackPosition(h->track));
}
static void AIL_set_sample_loop_block(HSAMPLE h, int start, int end) {
    int bytes = SDL_max(1, h->frame_size);
    h->loop_start = SDL_max(start, 0) / bytes;
    h->loop_end = end > 0 ? end / bytes : 0;
}

static void AIL_start_sample(HSAMPLE h);
static void AIL_resume_sample(HSAMPLE h) {
    if (MIX_TrackPaused(h->track)) MIX_ResumeTrack(h->track);
    else AIL_start_sample(h);
}
static void AIL_set_sample_pan(HSAMPLE h, int pan) {
    h->pan = SDL_clamp((pan - 64) / (pan < 64 ? 64.0f : 63.0f), -1, 1);
    position(h);
}
static void AIL_set_sample_volume(HSAMPLE h, int volume) {
    h->volume = volume / 127.0f;
    position(h);
}
static void AIL_set_3D_position(HSAMPLE h, float x, float y, float z) {
    VectorSet(h->origin, x, y, z);
    position(h);
}
static void AIL_set_3D_velocity_vector(HSAMPLE h, float x, float y, float z) {
    VectorSet(h->velocity, x, y, z);
}
static void AIL_3D_position(HSAMPLE h, float *x, float *y, float *z) {
    *x = h->origin[0]; *y = h->origin[1]; *z = h->origin[2];
}
static void AIL_set_3D_sample_distances(HSAMPLE h, float maximum, float minimum) {
    h->minimum = minimum;
    h->maximum = maximum;
}
static void AIL_set_3D_sample_obstruction(HSAMPLE h, float value) {
    h->obstruction = SDL_clamp(value, 0, 1);
    position(h);
}

#define AIL_start_3D_sample AIL_start_sample
#define AIL_stop_3D_sample AIL_stop_sample
#define AIL_end_3D_sample AIL_end_sample
#define AIL_resume_3D_sample AIL_resume_sample
#define AIL_3D_sample_status AIL_sample_status
#define AIL_set_3D_sample_volume AIL_set_sample_volume
#define AIL_set_3D_sample_loop_block AIL_set_sample_loop_block
#define AIL_set_3D_sample_loop_count AIL_set_sample_loop_count
#define AIL_set_3D_sample_offset AIL_set_sample_position
#define AIL_last_error SDL_GetError

// The native stereo provider has no EAX hardware or directional emitter cones.
#define AIL_set_3D_orientation(...) ((void)0)
#define AIL_set_3D_sample_preference(...) ((void)0)
#define AIL_set_3D_sample_effects_level(...) ((void)0)
#define AIL_set_3D_room_type(...) ((void)0)
#define AIL_3D_provider_attribute(...) ((void)0)
#define AIL_set_3D_provider_preference(...) ((void)0)
#define AIL_set_3D_speaker_type(...) ((void)0)
#define AIL_digital_CPU_percent(...) 0u

void S_DumpInfo(void);
#include "audio_policy.inc"

static void AIL_start_sample(HSAMPLE h) {
    SDL_PropertiesID props = SDL_CreateProperties();
    SDL_SetNumberProperty(props, MIX_PROP_PLAY_LOOPS_NUMBER, h->loops);
    if (h->start > 0 && h->start < h->frames)
        SDL_SetNumberProperty(props, MIX_PROP_PLAY_START_FRAME_NUMBER, h->start);
    if (h->loop_start > 0 && h->loop_start < h->frames)
        SDL_SetNumberProperty(props, MIX_PROP_PLAY_LOOP_START_FRAME_NUMBER, h->loop_start);
    if (h->loop_end > h->loop_start && h->loop_end <= h->frames)
        SDL_SetNumberProperty(props, MIX_PROP_PLAY_MAX_FRAME_NUMBER, h->loop_end);
    position(h);
    if (!MIX_PlayTrack(h->track, props)) Com_Printf("Audio play failed: %s\n", SDL_GetError());
    else if (h == s_mp3Sample) ++movies;
    else if (h == s_musicChannels[0].handle || h == s_musicChannels[1].handle) ++music;
    else if (h->spatial && !h->dialogue) {
        ++effects;
#ifdef ALICE_AUTOMATION
        printf("EFFECT %s\n", h->sound);
#endif
    }
    else ++speech;
    SDL_DestroyProperties(props);
}

static struct _SAMPLE voices[MAX_MILES_CHANNELS + MAX_DIALOG_CHANNELS + 3];
static void write_header(void) {
    // Little-endian stereo PCM. Keep the header valid across sound restarts.
    uint32_t riff = written + 36;
    const uint8_t fmt[] = {16,0,0,0, 1,0, 2,0, 0x80,0xbb,0,0, 0,0xee,2,0, 4,0,16,0};
    rewind(dump);
    fwrite("RIFF", 1, 4, dump);
    fwrite(&riff, 4, 1, dump);
    fwrite("WAVEfmt ", 1, 8, dump);
    fwrite(fmt, 1, sizeof(fmt), dump);
    fwrite("data", 1, 4, dump);
    fwrite(&written, 4, 1, dump);
}

#ifdef __EMSCRIPTEN__
extern void WebAudio(const int16_t *pcm, int frames);
#endif

void AudioFrame(void) {
#ifndef __EMSCRIPTEN__
    if (!dump) return;
#endif
    if (!mixer) return;
    int remaining = SDL_clamp(cls.frametime, 1, 500) * 48;
    while (remaining > 0) {
        int16_t pcm[2048] = {0};
        int frames = SDL_min(remaining, 1024);
        int size = frames * 4;
        if (MIX_Generate(mixer, pcm, size) < 0) Sys_Error("Generating audio: %s", SDL_GetError());
#ifdef __EMSCRIPTEN__
        WebAudio(pcm, frames);
#else
        if (fwrite(pcm, 1, size, dump) != (size_t)size) Sys_Error("Writing audio capture");
        written += size;
#endif
        remaining -= frames;
    }
}

qboolean SNDDMA_Init(void) {
    const SDL_AudioSpec spec = {SDL_AUDIO_S16, 2, 48000};
    if (!MIX_Init()) return qfalse;
#ifdef __EMSCRIPTEN__
    mixer = MIX_CreateMixer(&spec);
#else
    if (audio_path) {
        mixer = MIX_CreateMixer(&spec);
        dump = NativeFOpen(audio_path, "wb");
        if (!dump || !mixer) Sys_Error("Offline audio: %s", SDL_GetError());
        written = 0;
        write_header();
    } else if (SDL_InitSubSystem(SDL_INIT_AUDIO)) {
        mixer = MIX_CreateMixerDevice(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK, NULL);
    }
#endif
    if (!mixer) {
        Com_Printf("No audio device: %s\n", SDL_GetError());
        MIX_Quit();
        return qfalse;
    }
    memset(voices, 0, sizeof(voices));
    memset(&listener, 0, sizeof(listener));
    memset(s_milesChannels, 0, sizeof(s_milesChannels));
    memset(s_dialogChannels, 0, sizeof(s_dialogChannels));
    memset(s_musicChannels, 0, sizeof(s_musicChannels));
    for (int i = 0; i < SDL_arraysize(voices); ++i) {
        voices[i].track = MIX_CreateTrack(mixer);
        if (!voices[i].track) Sys_Error("Creating audio track: %s", SDL_GetError());
    }
    int index = 0;
    for (int i = 0; i < MAX_MILES_CHANNELS; ++i) s_milesChannels[i].handle = &voices[index++];
    for (int i = 0; i < MAX_DIALOG_CHANNELS; ++i) s_dialogChannels[i].handle = &voices[index++];
    for (int i = 0; i < 2; ++i) s_musicChannels[i].handle = &voices[index++];
    s_mp3Sample = &voices[index++];
    s_milesProvider = (milesProvider_t){1, &listener, MAX_MILES_CHANNELS, PROVIDER_SOFTWARE, 0};
    dma = (dma_t){2, 0, 1, 16, 22050, NULL};
    init_sound_cvars();
    s_lastMasterVolume = S_MILES_GetMasterVolume();
    music_currentsong = -1;
    register_sound_commands();
    return qtrue;
}

void SNDDMA_Shutdown(void) {
    if (!mixer) return;
    S_MILES_ReleaseMP3Memory();
    MIX_DestroyMixer(mixer);
    mixer = NULL;
    s_mp3Sample = NULL;
    MIX_Quit();
    if (dump) {
        write_header();
        fclose(dump);
        dump = NULL;
    }
    Cmd_RemoveCommand("playmp3");
    Cmd_RemoveCommand("stopmp3");
    Cmd_RemoveCommand("loadsoundtrack");
    Cmd_RemoveCommand("playsong");
    printf("NATIVE audio effects=%u music=%u dialog=%u cinematic=%u bytes=%u\n",
           effects, music, speech, movies, written);
}

void S_PrintInfo(void) { Com_Printf("SDL3_mixer: %d sample voices\n", (int)SDL_arraysize(voices)); }
void S_DumpInfo(void) { S_PrintInfo(); }
// Only referenced by the alternate DirectSound software mixer.
int SNDDMA_GetDMAPos(void) { return 0; }
void SNDDMA_BeginPainting(void) {}
void SNDDMA_Submit(void) {}

#ifdef ALICE_AUTOMATION
#include "audio_test.inc"
#endif
