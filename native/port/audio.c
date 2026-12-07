// Device interface for the original software mixer.
#include "snd_local.h"
#include "snd_public.h"
#include "host.h"

int USE_MILES;
static SDL_AudioStream *stream;
static int play_cursor;

static void SDLCALL pull(void *unused, SDL_AudioStream *out, int requested, int total) {
    while (requested > 0) {
        int len = SDL_min(requested, (dma.samples - play_cursor) * 2);
        if (!SDL_PutAudioStreamData(out, dma.buffer + play_cursor * 2, len)) return;
        memset(dma.buffer + play_cursor * 2, 0, len);
        play_cursor = (play_cursor + len / 2) % dma.samples;
        requested -= len;
    }
}

qboolean SNDDMA_Init(void) {
    SDL_AudioSpec spec = {SDL_AUDIO_S16, 2, 22050};
    if (!SDL_InitSubSystem(SDL_INIT_AUDIO) ||
        !(stream = SDL_OpenAudioDeviceStream(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK, &spec, pull, NULL))) {
        Com_Printf("No audio device: %s\n", SDL_GetError());
        return qfalse;
    }
    play_cursor = 0;
    dma = (dma_t){2, 32768, 1, 16, spec.freq, SDL_calloc(32768, 2)};
    if (!dma.buffer) Sys_Error("Out of memory allocating audio ring");
    S_real_StartSound = S_QUAKE_StartSound;
    S_real_ClearLoopingSounds = S_QUAKE_ClearLoopingSounds;
    S_real_AddLoopingSound = S_QUAKE_AddLoopingSound;
    S_real_Respatialize = S_QUAKE_Respatialize;
    S_real_StopAllSounds = S_QUAKE_StopAllSounds;
    S_real_Update = S_QUAKE_Update;
    S_real_StopSound = S_QUAKE_StopSound;
    return SDL_ResumeAudioStreamDevice(stream);
}

void SNDDMA_Shutdown(void) {
    if (stream) SDL_DestroyAudioStream(stream);
    stream = NULL;
    SDL_free(dma.buffer);
    dma.buffer = NULL;
}
int SNDDMA_GetDMAPos(void) {
    SDL_LockAudioStream(stream);
    int play = play_cursor;
    SDL_UnlockAudioStream(stream);
    return play;
}
void SNDDMA_BeginPainting(void) { SDL_LockAudioStream(stream); }
void SNDDMA_Submit(void) { SDL_UnlockAudioStream(stream); }
void S_PrintInfo(void) { Com_Printf("SDL software mixer at %d Hz\n", dma.speed); }
void S_DumpInfo(void) { S_PrintInfo(); }
qboolean S_NeedFullRestart(void) { return qfalse; }
void S_FadeSound(float time) {}
qboolean S_MILES_Preload_MP3File(const char *name) { return qfalse; }
qboolean S_MILES_Play_LoadedMP3(int loop) { return qfalse; }
void S_MILES_ReleaseMP3Memory(void) {}
void MUSIC_StopChannel(int channel) {}
int MUSIC_CurrentSongChannel(void) { return -1; }
qboolean MUSIC_PlaySong(const char *name) { return qfalse; }
void MUSIC_UpdateMusicVolumes(void) {}
void MUSIC_CheckForStoppedSongs(void) {}
