// Optional single-threaded fallback for workers without WebCodecs AV1.
#include <aom/aom_decoder.h>
#include <aom/aomdx.h>
#include <emscripten.h>
#include <string.h>

enum { W = 512, H = 256 };
static aom_codec_ctx_t codec;
static unsigned char packet[W * H], rgba[W * H * 4];

EMSCRIPTEN_KEEPALIVE void endMovie(void) {
    if (codec.iface) aom_codec_destroy(&codec);
    memset(&codec, 0, sizeof(codec));
}

EMSCRIPTEN_KEEPALIVE unsigned char *beginMovie(void) {
    endMovie();
    aom_codec_dec_cfg_t config = {.threads = 1, .allow_lowbitdepth = 1};
    if (aom_codec_dec_init(&codec, aom_codec_av1_dx(), &config, 0) ||
        aom_codec_control(&codec, AOMD_SET_FRAME_SIZE_LIMIT, (unsigned)(W * H))) {
        endMovie();
        return NULL;
    }
    return packet;
}

static unsigned char clip(int scaled) {
    int value = (scaled + 128) >> 8;
    return value < 0 ? 0 : value > 255 ? 255 : value;
}

EMSCRIPTEN_KEEPALIVE unsigned char *decodeMovie(unsigned size) {
    if (!size || size > sizeof(packet) || !codec.iface ||
        aom_codec_decode(&codec, packet, size, NULL)) return NULL;
    aom_codec_iter_t iter = NULL;
    const aom_image_t *img = aom_codec_get_frame(&codec, &iter);
    if (!img || img->fmt != AOM_IMG_FMT_I420 || img->d_w != W || img->d_h != H) return NULL;
    // Limited-range BT.601, matching the 8-bit 4:2:0 video conversion.
    unsigned char *dst = rgba;
    for (int y = 0; y < H; ++y) {
        const unsigned char *luma = img->planes[0] + y * img->stride[0];
        const unsigned char *u = img->planes[1] + (y / 2) * img->stride[1];
        const unsigned char *v = img->planes[2] + (y / 2) * img->stride[2];
        for (int x = 0; x < W; ++x) {
            int lum = 298 * (luma[x] - 16);
            int cb = u[x / 2] - 128, cr = v[x / 2] - 128;
            *dst++ = clip(lum + 409 * cr);
            *dst++ = clip(lum - 100 * cb - 208 * cr);
            *dst++ = clip(lum + 516 * cb);
            *dst++ = 255;
        }
    }
    return rgba;
}
