// Compare decoded RGB against the lossless version. Both images must be
// fully opaque, including textures whose FTX header says alpha is unused.
#include <stdint.h>
#include <string.h>
#include <webp/decode.h>
#include <webp/encode.h>

int scenery(const uint8_t *src, int size, int width, int height, uint8_t *out) {
    int w, h;
    if (width < 1 || height < 1 || width > 4096 || height > 4096 ||
        !WebPGetInfo(src, size, &w, &h) || w != width || h != height) return -1;
    uint8_t *original = WebPDecodeRGBA(src, size, &w, &h);
    if (!original) return -1;
    uint8_t *encoded = NULL, *test = NULL;
    int result = 0;
    int pixels = w * h;
    for (int i = 0; i < pixels; ++i)
        if (original[4*i+3] != 255) goto done;
    size_t bytes = WebPEncodeRGBA(original, w, h, 4*w, 98, &encoded);
    if (!bytes) { result = -1; goto done; }
    if (bytes >= (size_t)size) goto done;
    test = WebPDecodeRGBA(encoded, bytes, &w, &h);
    if (!test || w != width || h != height) { result = -1; goto done; }
    int64_t sse = 0;
    for (int i = 0; i < pixels * 4; ++i) {
        int d = original[i] - test[i];
        sse += d * d;
    }
    // At least 40 dB per texture, averaged over RGB channels only.
    if (sse * 10000 <= (int64_t)pixels * 3 * 255 * 255) {
        memcpy(out, encoded, bytes);
        result = (int)bytes;
    }
done:
    WebPFree(original);
    WebPFree(encoded);
    WebPFree(test);
    return result;
}
