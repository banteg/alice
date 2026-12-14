#include "tr_local.h"
#include "host.h"

static float anisotropy;
#ifndef GL_TEXTURE_MAX_ANISOTROPY_EXT
#define GL_TEXTURE_MAX_ANISOTROPY_EXT 0x84FE
#define GL_MAX_TEXTURE_MAX_ANISOTROPY_EXT 0x84FF
#endif
void InitFiltering(bool supported) {
    cvar_t *limit = ri.Cvar_Get("r_ext_max_anisotropy", "16", CVAR_ARCHIVE | CVAR_LATCH);
    float maximum = 1.0f;
    anisotropy = 0;
    if (r_allowExtensions->integer && supported) {
        glGetFloatv(GL_MAX_TEXTURE_MAX_ANISOTROPY_EXT, &maximum);
        anisotropy = fminf(maximum, fmaxf(1.0f, limit->value));
    }
#ifdef ALICE_AUTOMATION
    printf("QUALITY primitives=%d bias=%d curve=%d subdivisions=%d vsync=%d anisotropy=%.2f max=%.2f\n",
           r_primitives->integer, r_lodbias->integer, r_lodCurveError->integer,
           r_subdivisions->integer, r_swapInterval->integer, anisotropy, maximum);
#endif
}

void GLimp_SetAnisotropy(int filter) {
    if (!anisotropy) return;
    bool mipmap = filter >= GL_NEAREST_MIPMAP_NEAREST && filter <= GL_LINEAR_MIPMAP_LINEAR;
    glTexParameterf(GL_TEXTURE_2D, GL_TEXTURE_MAX_ANISOTROPY_EXT, mipmap ? anisotropy : 1.0f);
}

#ifdef ALICE_AUTOMATION
float BoundAnisotropy(void) {
    float value = 1.0f;
    if (anisotropy) glGetTexParameterfv(GL_TEXTURE_2D, GL_TEXTURE_MAX_ANISOTROPY_EXT, &value);
    return value;
}
#endif

resolution_t g_ValidResolutions[MAX_VALID_RESOLUTIONS];
int g_NumValidRes;

static void add_mode(int w, int h) {
    if (g_NumValidRes < MAX_VALID_RESOLUTIONS)
        g_ValidResolutions[g_NumValidRes++] = (resolution_t){w, h};
}

static resolution_t custom_mode(void) {
    int width = display_width ? display_width : Cvar_VariableIntegerValue("r_customwidth");
    int height = display_height ? display_height : Cvar_VariableIntegerValue("r_customheight");
    if (width < 320 || width > 8192 || height < 240 || height > 8192) {
        Com_Printf("Invalid custom size %dx%d, using 1280x720\n", width, height);
        width = 1280;
        height = 720;
    }
    if (!hidden) {
        Cvar_SetValue("r_customwidth", width);
        Cvar_SetValue("r_customheight", height);
    }
    return (resolution_t){width, height};
}

int DisplayModes(void) {
    // Preset indices are archived in r_mode. Keep them stable even if the
    // requested command-line size (slot zero) duplicates a preset.
    g_NumValidRes = 0;
    resolution_t custom = custom_mode();
    add_mode(custom.width, custom.height);
    add_mode(640, 480);
    add_mode(800, 600);
    add_mode(1024, 768);
    add_mode(1440, 900);
    add_mode(1920, 1080);
    add_mode(1280, 720);
    int index = r_mode->integer;
    if (index < 0 || index >= g_NumValidRes) {
        // The old renderer used -1 for the custom size. Keep the actual
        // selected index valid in the resolution selector and the profile.
        index = 0;
        Cvar_Set("r_mode", "0");
    }
    return index;
}

static char pending_capture[2048];

#ifdef ALICE_AUTOMATION
int draw_every, drive_frame;

// Seeking a long input recording still runs simulation, sound, scene
// assembly and every SDL event. Always draw explicitly requested captures.
int SkipDriveDraw(void) {
    return driving && draw_every > 1 && drive_frame > 1 && drive_frame % draw_every &&
           !pending_capture[0] && frames_left > 1;
}
#endif

void CaptureNextFrame(const char *path) {
    if (pending_capture[0]) Sys_Error("Only one capture per frame");
    if (SDL_strlcpy(pending_capture, path, sizeof(pending_capture)) >= sizeof(pending_capture))
        Sys_Error("Capture path too long");
}

static void capture(const char *path) {
    SDL_Surface *pixels = SDL_CreateSurface(glConfig.vidWidth, glConfig.vidHeight, SDL_PIXELFORMAT_RGBA32);
    if (!pixels) Sys_Error("Allocating frame: %s", SDL_GetError());
    glReadBuffer(GL_BACK);
    glReadPixels(0, 0, pixels->w, pixels->h, GL_RGBA, GL_UNSIGNED_BYTE, pixels->pixels);
    for (int i = 3; i < pixels->h * pixels->pitch; i += 4) ((byte *)pixels->pixels)[i] = 255;
    if (!SDL_FlipSurface(pixels, SDL_FLIP_VERTICAL) || !SDL_SavePNG(pixels, path))
        Sys_Error("Saving %s: %s", path, SDL_GetError());
    SDL_DestroySurface(pixels);
}

void CaptureFrame(void) {
    if (pending_capture[0]) {
        capture(pending_capture);
        pending_capture[0] = 0;
    }
    if (frames_left == 1 && capture_path) capture(capture_path);
}

int g_bIsBigSuspended;

// The recovered renderer has a supported single-threaded command path.
qboolean GLimp_SpawnRenderThread(void (*function)(void)) { return qfalse; }
void GLimp_FrontEndSleep(void) {}
void *GLimp_RendererSleep(void) { return NULL; }
void GLimp_WakeRenderer(void *data) {}
void GLimp_Suspend(void) { g_bIsBigSuspended = 1; }
void GLimp_Resume(void) { g_bIsBigSuspended = 0; }
void GLimp_LogComment(char *comment) {}
