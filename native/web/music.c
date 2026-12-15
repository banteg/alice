// SDL_mixer's regular MP3 loader scans the entire stream for a seek table.
// Reuse its bundled dr_mp3 decoder, with a known duration from the packer,
// and let the mixer pull raw PCM only as playback advances.
#include "music.h"
#include <opusfile.h>
#define DR_MP3_FLOAT_OUTPUT
#define DR_MP3_NO_STDIO
#include "dr_mp3.h"

typedef struct {
    FILE *file;
    drmp3 decoder;
    OggOpusFile *opus;
    Sint64 bytes, position;
    int stride;
} Song;

static size_t read_mp3(void *file, void *data, size_t len) {
    return fread(data, 1, len, file);
}

static drmp3_bool32 seek_mp3(void *file, int offset, drmp3_seek_origin origin) {
    if (origin == DRMP3_SEEK_END) return DRMP3_FALSE;
    return fseek(file, offset, origin == DRMP3_SEEK_SET ? SEEK_SET : SEEK_CUR) == 0;
}

static Sint64 pcm_size(void *ptr) { return ((Song *)ptr)->bytes; }

static Sint64 pcm_seek(void *ptr, Sint64 offset, SDL_IOWhence whence) {
    Song *s = ptr;
    if (whence == SDL_IO_SEEK_CUR) offset += s->position;
    if (whence == SDL_IO_SEEK_END) offset += s->bytes;
    if (offset < 0 || offset > s->bytes || offset % s->stride) return -1;
    if (offset != s->position) {
        Sint64 frame = offset / s->stride;
        if (s->opus ? op_pcm_seek(s->opus, frame) != 0
                    : !drmp3_seek_to_pcm_frame(&s->decoder, frame)) return -1;
    }
    return s->position = offset;
}

static size_t pcm_read(void *ptr, void *data, size_t len, SDL_IOStatus *status) {
    Song *s = ptr;
    size_t n = SDL_min(len, (size_t)(s->bytes - s->position)) / s->stride;
    size_t bytes = 0;
    if (s->opus) {
        // Each read can stop at a packet boundary. Only report EOF after
        // filling the mixer's request or reaching the last granule.
        while (bytes < n * s->stride) {
            float *out = (float *)((Uint8 *)data + bytes);
            int got = op_read_float_stereo(s->opus, out, (n * s->stride - bytes) / sizeof(float));
            if (got <= 0) {
                *status = SDL_IO_STATUS_ERROR;
                SDL_SetError("Incomplete Opus track (%d)", got);
                return bytes;
            }
            bytes += got * s->stride;
            s->position += got * s->stride;
        }
    } else {
        bytes = drmp3_read_pcm_frames_f32(&s->decoder, n, data) * s->stride;
        s->position += bytes;
    }
    if (bytes < len) *status = SDL_IO_STATUS_EOF;
    return bytes;
}

static bool pcm_close(void *ptr) {
    Song *s = ptr;
    if (s->opus) op_free(s->opus);
    if (s->file) {
        drmp3_uninit(&s->decoder);
        fclose(s->file);
    }
    SDL_free(s);
    return true;
}

bool StreamMusic(MIX_Track *track, const void *record, int size, SDL_AudioSpec *spec, Sint64 *frames) {
    bool compact = size == 8 && !memcmp(record, "AMP2", 4);
    if (!compact && (size != 12 || memcmp(record, "AMP1", 4))) return false;
    Uint32 fields[3] = {0};
    memcpy(fields, record, size);
    char path[64];
    SDL_snprintf(path, sizeof(path), "/game/base/music/%u.%s", fields[1], compact ? "opus" : "mp3");
    Song *s = SDL_calloc(1, sizeof(*s));
    if (!s) return false;
    if (compact) {
        s->opus = op_open_file(path, NULL);
        if (!s->opus || !op_seekable(s->opus) || (*frames = op_pcm_total(s->opus, -1)) <= 0) {
            pcm_close(s);
            return SDL_SetError("Invalid Opus track %s", path);
        }
        *spec = (SDL_AudioSpec){SDL_AUDIO_F32, 2, 48000};
    } else {
        s->file = fopen(path, "rb");
        // Suppress the optional tail scan for ID3 tags.
        if (!s->file || !drmp3_init(&s->decoder, read_mp3, seek_mp3, NULL, NULL, s->file, NULL)) {
            if (s->file) fclose(s->file);
            SDL_free(s);
            return false;
        }
        *frames = fields[2];
        *spec = (SDL_AudioSpec){SDL_AUDIO_F32, (int)s->decoder.channels, (int)s->decoder.sampleRate};
    }
    s->stride = SDL_AUDIO_FRAMESIZE(*spec);
    s->bytes = s->stride * *frames;
    SDL_IOStreamInterface callbacks;
    SDL_INIT_INTERFACE(&callbacks);
    callbacks.size = pcm_size;
    callbacks.seek = pcm_seek;
    callbacks.read = pcm_read;
    callbacks.close = pcm_close;
    SDL_IOStream *io = SDL_OpenIO(&callbacks, s);
    if (!io) {
        pcm_close(s);
        return false;
    }
    return MIX_SetTrackRawIOStream(track, io, spec, true);
}
