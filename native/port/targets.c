// Optional offscreen antialiasing for the compatibility renderer. Multisample
// resolves must preserve dimensions. Supersampling is a second, filtered blit.
#include "tr_local.h"
#include "host.h"
#include "window_gamma.h"
#include "targets.h"

typedef struct {
    GLuint id, color, depth;
} target_t;

static struct {
    PFNGLGENFRAMEBUFFERSPROC gen;
    PFNGLDELETEFRAMEBUFFERSPROC remove;
    PFNGLBINDFRAMEBUFFERPROC bind;
    PFNGLCHECKFRAMEBUFFERSTATUSPROC status;
    PFNGLFRAMEBUFFERRENDERBUFFERPROC attach;
    PFNGLGENRENDERBUFFERSPROC gen_rb;
    PFNGLDELETERENDERBUFFERSPROC remove_rb;
    PFNGLBINDRENDERBUFFERPROC bind_rb;
    PFNGLRENDERBUFFERSTORAGEPROC store;
    PFNGLRENDERBUFFERSTORAGEMULTISAMPLEPROC store_ms;
    PFNGLBLITFRAMEBUFFERPROC blit;
} fb;

static struct {
    cvar_t *multisamples, *ssaa;
    int width, height, scene_width, scene_height, max_size, max_samples;
    int requested, samples;
    float scale;
    target_t scene, resolve;
    bool active;
} aa;

void Targets_Init(void) {
    aa.multisamples = ri.Cvar_Get("r_multisamples", "0", CVAR_ARCHIVE);
    aa.ssaa = ri.Cvar_Get("r_ssaa", "1", CVAR_ARCHIVE);
    if (!r_allowExtensions->integer) return;
    bool ext = SDL_GL_ExtensionSupported("GL_EXT_framebuffer_object") &&
               SDL_GL_ExtensionSupported("GL_EXT_packed_depth_stencil") &&
               SDL_GL_ExtensionSupported("GL_EXT_framebuffer_blit");
    if (!ext && !SDL_GL_ExtensionSupported("GL_ARB_framebuffer_object")) return;
#define PROC(field, name) do { \
        fb.field = (__typeof__(fb.field))SDL_GL_GetProcAddress(ext ? "gl" #name "EXT" : "gl" #name); \
        if (!fb.field) return; \
    } while (0)
    PROC(gen, GenFramebuffers);
    PROC(remove, DeleteFramebuffers);
    PROC(bind, BindFramebuffer);
    PROC(status, CheckFramebufferStatus);
    PROC(attach, FramebufferRenderbuffer);
    PROC(gen_rb, GenRenderbuffers);
    PROC(remove_rb, DeleteRenderbuffers);
    PROC(bind_rb, BindRenderbuffer);
    PROC(store, RenderbufferStorage);
    PROC(blit, BlitFramebuffer);
    glGetIntegerv(GL_MAX_RENDERBUFFER_SIZE, &aa.max_size);
    if (!ext || SDL_GL_ExtensionSupported("GL_EXT_framebuffer_multisample")) {
        PROC(store_ms, RenderbufferStorageMultisample);
        glGetIntegerv(GL_MAX_SAMPLES, &aa.max_samples);
    }
#undef PROC
}

static void destroy(target_t *target) {
    if (!target->id) return;
    fb.remove(1, &target->id);
    fb.remove_rb(1, &target->color);
    fb.remove_rb(1, &target->depth);
    *target = (target_t){0};
}

void Targets_Shutdown(void) {
    destroy(&aa.scene);
    destroy(&aa.resolve);
    memset(&aa, 0, sizeof(aa));
    memset(&fb, 0, sizeof(fb));
}

static void storage(GLuint *id, GLenum format, int samples) {
    fb.gen_rb(1, id);
    fb.bind_rb(GL_RENDERBUFFER, *id);
    if (samples)
        fb.store_ms(GL_RENDERBUFFER, samples, format, aa.scene_width, aa.scene_height);
    else
        fb.store(GL_RENDERBUFFER, format, aa.scene_width, aa.scene_height);
}

static bool create(target_t *target, int samples) {
    fb.gen(1, &target->id);
    if (!target->id) return false;
    fb.bind(GL_FRAMEBUFFER, target->id);
    storage(&target->color, GL_RGBA8, samples);
    fb.attach(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_RENDERBUFFER, target->color);
    storage(&target->depth, GL_DEPTH24_STENCIL8, samples);
    fb.attach(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, target->depth);
    fb.attach(GL_FRAMEBUFFER, GL_STENCIL_ATTACHMENT, GL_RENDERBUFFER, target->depth);
    fb.bind_rb(GL_RENDERBUFFER, 0);
    glDrawBuffer(GL_COLOR_ATTACHMENT0);
    glReadBuffer(GL_COLOR_ATTACHMENT0);
    bool complete = fb.status(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE;
    if (complete && samples) glGetIntegerv(GL_SAMPLES, &aa.samples);
    fb.bind(GL_FRAMEBUFFER, 0);
    GLenum error = glGetError();
    if (complete && !error) return true;
    Com_Printf("Cannot allocate %dx%d, %d samples (GL %#x)\n",
               aa.scene_width, aa.scene_height, samples, error);
    return false;
}

static void allocate(void) {
    int max_samples = aa.max_samples < aa.requested ? aa.max_samples : aa.requested;
    int samples = 0;
    for (int n = 2; n <= max_samples && n <= 16; n *= 2) samples = n;
    // A desktop fullscreen resize can multiply the requested storage. Try
    // fewer samples first, then reduce the supersampling ratio in 1/4 steps.
    for (float scale = aa.scale; ; scale = fmaxf(1, scale - 0.25f)) {
        aa.scene_width = (int)lround(aa.width * (double)scale);
        aa.scene_height = (int)lround(aa.height * (double)scale);
        for (int n = samples; ; n = n > 2 ? n / 2 : 0) {
            if (!n && scale == 1) return;
            bool resolve = n && scale > 1;
            uint64_t bytes = (uint64_t)aa.scene_width * aa.scene_height *
                             ((n ? n : 1) + resolve) * 8;
            if (bytes <= 384u * 1024u * 1024u && aa.scene_width <= aa.max_size &&
                aa.scene_height <= aa.max_size && create(&aa.scene, n) &&
                (!resolve || create(&aa.resolve, 0))) return;
            destroy(&aa.scene);
            destroy(&aa.resolve);
            aa.samples = 0;
            if (!n) break;
        }
    }
}

static bool configure(void) {
    int requested = aa.multisamples->integer;
    float scale = fminf(2, fmaxf(1, aa.ssaa->value));
    if (aa.width == glConfig.vidWidth && aa.height == glConfig.vidHeight &&
        requested == aa.requested && scale == aa.scale) return false;
    destroy(&aa.scene);
    destroy(&aa.resolve);
    aa.width = glConfig.vidWidth;
    aa.height = glConfig.vidHeight;
    aa.requested = requested;
    aa.scale = scale;
    aa.samples = 0;
    allocate();
    if (requested > 1 || scale > 1)
        Com_Printf("Antialiasing: %dx%d with %d samples for %dx%d\n",
                   aa.scene_width, aa.scene_height, aa.samples, aa.width, aa.height);
#ifdef ALICE_AUTOMATION
    printf("TARGET output=%dx%d scene=%dx%d samples=%d limit=%d active=%d\n",
           aa.width, aa.height, aa.scene_width, aa.scene_height,
           aa.samples, aa.max_samples, !!aa.scene.id);
#endif
    return true;
}

#ifdef ALICE_AUTOMATION
#include "target_probe.inc"
#endif

void Targets_DrawBuffer(GLenum buffer) {
    if (aa.active) fb.bind(GL_FRAMEBUFFER, 0);
    aa.active = false;
    WindowGamma_Begin();
    if (buffer == GL_BACK) {
        bool changed = configure();
        if (aa.scene.id) {
            fb.bind(GL_FRAMEBUFFER, aa.scene.id);
            aa.active = true;
        }
#ifdef ALICE_AUTOMATION
        if (changed && Cvar_VariableIntegerValue("test_targets")) probe_targets();
#else
        (void)changed;
#endif
        if (aa.active) return;
    }
    glDrawBuffer(buffer);
}

// Round both endpoints instead of rounding the size separately, so two
// adjacent scissor rectangles share an edge even at non-integral scales.
static void scale_rect(GLint *x, GLint *y, GLsizei *w, GLsizei *h) {
    if (!aa.active) return;
    double sx = (double)aa.scene_width / aa.width, sy = (double)aa.scene_height / aa.height;
    GLint x0 = (GLint)lround(*x * sx), y0 = (GLint)lround(*y * sy);
    *w = (GLsizei)lround((*x + (double)*w) * sx) - x0;
    *h = (GLsizei)lround((*y + (double)*h) * sy) - y0;
    *x = x0;
    *y = y0;
}

void Targets_Viewport(GLint x, GLint y, GLsizei w, GLsizei h) {
    scale_rect(&x, &y, &w, &h);
    glViewport(x, y, w, h);
}

void Targets_Scissor(GLint x, GLint y, GLsizei w, GLsizei h) {
    scale_rect(&x, &y, &w, &h);
    glScissor(x, y, w, h);
}

static void copy_to_back(GLbitfield mask) {
    int w = aa.scene_width, h = aa.scene_height;
    glPushAttrib(GL_SCISSOR_BIT);
    glDisable(GL_SCISSOR_TEST);
    fb.bind(GL_READ_FRAMEBUFFER, aa.scene.id);
    if (aa.resolve.id) {
        fb.bind(GL_DRAW_FRAMEBUFFER, aa.resolve.id);
        fb.blit(0, 0, w, h, 0, 0, w, h, mask, GL_NEAREST);
        fb.bind(GL_READ_FRAMEBUFFER, aa.resolve.id);
    }
    fb.bind(GL_DRAW_FRAMEBUFFER, 0);
    glDrawBuffer(GL_BACK);
    bool filter = mask == GL_COLOR_BUFFER_BIT && (aa.width != w || aa.height != h);
    fb.blit(0, 0, w, h, 0, 0, aa.width, aa.height, mask, filter ? GL_LINEAR : GL_NEAREST);
    fb.bind(GL_READ_FRAMEBUFFER, 0);
    glPopAttrib();
}

void Targets_Present(void) {
    if (!aa.active) return;
    copy_to_back(GL_COLOR_BUFFER_BIT);
    aa.active = false;
}

void Targets_ReadPixels(GLint x, GLint y, GLsizei w, GLsizei h,
                        GLenum format, GLenum type, void *pixels) {
    if (aa.active) {
        GLbitfield mask = format == GL_DEPTH_COMPONENT ? GL_DEPTH_BUFFER_BIT :
                          format == GL_STENCIL_INDEX ? GL_STENCIL_BUFFER_BIT : GL_COLOR_BUFFER_BIT;
        copy_to_back(mask);
    }
    glReadPixels(x, y, w, h, format, type, pixels);
    if (format == GL_RGB && type == GL_UNSIGNED_BYTE) WindowGamma_ReadRGB(pixels, w, h);
    if (aa.active) fb.bind(GL_FRAMEBUFFER, aa.scene.id);
}
