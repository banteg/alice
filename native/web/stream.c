#include "q_shared.h"
#include "qcommon.h"
#include "stream.h"
#include <emscripten.h>
#include <opus.h>
#include <src/webp/decode.h>
#include <SDL3/SDL.h>

EM_JS(bool, StreamedMedia, (void), {
    return !!Module['streaming'];
});

bool StreamTexture(const void *encoded, int size, void *rgba, int width, int height) {
    int w, h;
    return size > 0 && WebPGetInfo(encoded, size, &w, &h) && w == width && h == height &&
           WebPDecodeRGBAInto(encoded, size, rgba, width * height * 4, width * 4);
}

// AOP1 holds the RIFF prefix and suffix followed by a pre-skip and a
// sequence of length-prefixed mono Opus packets. Keep the original sample
// count and rate so that dialogue timing, loops and the 8-bit mode still work.
void *StreamWave(const void *encoded, int size, int *length) {
    const Uint8 *src = encoded;
    if (size < 18 || memcmp(src, "AOP1", 4)) return NULL;
    Uint32 prefix, bytes, suffix;
    memcpy(&prefix, src + 4, 4);
    memcpy(&bytes, src + 8, 4);
    memcpy(&suffix, src + 12, 4);
    if (prefix < 44 || prefix > size - 18 || suffix > size - 18 - prefix ||
        !bytes || bytes > 16 * 1024 * 1024 || (bytes & 1)) return NULL;
    Uint32 rate;
    memcpy(&rate, src + 16 + 24, 4);
    if (rate != 22050 && rate != 44100) return NULL;
    int pos = 16 + prefix + suffix;
    int delay = src[pos] | src[pos+1] << 8;
    pos += 2;
    if (delay > 960) return NULL;
    int capacity = (int)((Uint64)(bytes / 2) * 48000 / rate) + delay + 2 * 960;
    opus_int16 *raw = SDL_malloc(capacity * sizeof(*raw));
    OpusDecoder *decoder = opus_decoder_create(48000, 1, NULL);
    int used = 0;
    Uint8 *wave = NULL, *pcm = NULL;
    if (!decoder || !raw) goto done;
    while (pos < size) {
        if (pos + 2 > size || used + 960 > capacity) goto done;
        int n = src[pos] | src[pos+1] << 8;
        pos += 2;
        if (!n || n > size - pos || opus_decode(decoder, src + pos, n, raw + used, 960, 0) != 960)
            goto done;
        used += 960;
        pos += n;
    }
    const SDL_AudioSpec input = {SDL_AUDIO_S16, 1, 48000};
    const SDL_AudioSpec output = {SDL_AUDIO_S16LE, 1, (int)rate};
    int count;
    if (used <= delay || !SDL_ConvertAudioSamples(&input, (Uint8 *)(raw + delay),
            (used - delay) * 2, &output, &pcm, &count) || count < (int)bytes) goto done;
    *length = prefix + bytes + suffix;
    wave = Z_TagMalloc(*length, TAG_SOUND);
    memcpy(wave, src + 16, prefix);
    memcpy(wave + prefix, pcm, bytes);
    memcpy(wave + prefix + bytes, src + 16 + prefix, suffix);
done:
    if (decoder) opus_decoder_destroy(decoder);
    SDL_free(raw);
    SDL_free(pcm);
    return wave;
}
