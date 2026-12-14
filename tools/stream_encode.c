// Offline helper for stream_pack.py. Link the same dr_mp3 header as the player.
#include <SDL3/SDL.h>
#include <opus.h>
#include <webp/encode.h>
#include <webp/decode.h>
#define DR_MP3_IMPLEMENTATION
#define DR_MP3_FLOAT_OUTPUT
#define DR_MP3_NO_STDIO
#include "dr_mp3.h"

int music_frames(const unsigned char *data, int size) {
    drmp3 stream;
    if (!drmp3_init_memory(&stream, data, size, NULL)) return 0;
    drmp3_uint64 n = drmp3_get_pcm_frame_count(&stream);
    drmp3_uninit(&stream);
    return n < INT_MAX ? (int)n : 0;
}

int texture(const unsigned char *rgba, int width, int height, unsigned char *out, int limit) {
    WebPConfig config;
    WebPPicture pic;
    WebPMemoryWriter writer;
    if (!WebPConfigInit(&config) || !WebPConfigLosslessPreset(&config, 6) ||
        !WebPPictureInit(&pic)) return 0;
    // Preserve RGB under fully transparent pixels for mipmaps and filtering.
    config.exact = 1;
    pic.use_argb = 1;
    pic.width = width;
    pic.height = height;
    WebPMemoryWriterInit(&writer);
    pic.writer = WebPMemoryWrite;
    pic.custom_ptr = &writer;
    int n = 0;
    if (WebPPictureImportRGBA(&pic, rgba, width * 4) && WebPEncode(&config, &pic) &&
        writer.size <= (size_t)limit) {
        int w, h;
        uint8_t *decoded = WebPDecodeRGBA(writer.mem, writer.size, &w, &h);
        if (decoded && w == width && h == height && !memcmp(rgba, decoded, w * h * 4)) {
            n = (int)writer.size;
            memcpy(out, writer.mem, n);
        }
        WebPFree(decoded);
    }
    WebPPictureFree(&pic);
    WebPMemoryWriterClear(&writer);
    return n;
}

// Each clip has its own prediction state. Record the encoder delay followed
// by 20 ms mono Opus packets, each prefixed with a little-endian byte count.
int sound(const unsigned char *data, int size, int rate, unsigned char *out, int limit) {
    const SDL_AudioSpec input = {SDL_AUDIO_S16LE, 1, rate};
    const SDL_AudioSpec output = {SDL_AUDIO_S16, 1, 48000};
    Uint8 *pcm;
    int bytes;
    if (!SDL_ConvertAudioSamples(&input, data, size, &output, &pcm, &bytes)) return 0;
    OpusEncoder *enc = opus_encoder_create(48000, 1, OPUS_APPLICATION_AUDIO, NULL);
    int delay, total = 0;
    if (!enc || opus_encoder_ctl(enc, OPUS_SET_BITRATE(48000)) ||
        opus_encoder_ctl(enc, OPUS_GET_LOOKAHEAD(&delay))) goto done;
    out[0] = delay;
    out[1] = delay >> 8;
    int cursor = 2;
    // Include a little silence beyond the delay so resampling never loses
    // the last source frame even for very short or non-integral clips.
    for (int pos = 0; pos < bytes / 2 + delay + 16; pos += 960) {
        opus_int16 frame[960] = {0};
        if (pos * 2 < bytes)
            memcpy(frame, pcm + pos * 2, SDL_min(bytes - pos * 2, (int)sizeof(frame)));
        if (cursor + 2 >= limit) goto done;
        int n = opus_encode(enc, frame, 960, out + cursor + 2, SDL_min(1275, limit - cursor - 2));
        if (n <= 0) goto done;
        out[cursor] = n;
        out[cursor+1] = n >> 8;
        cursor += n + 2;
    }
    total = cursor;
done:
    if (enc) opus_encoder_destroy(enc);
    SDL_free(pcm);
    return total;
}
