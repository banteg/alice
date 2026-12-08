// The original renderer owns drawing, state, textures, shaders, and the HUD.
// This boundary creates a compatibility context and presents the back buffer.
#include "tr_local.h"
#include "host.h"
#include "window_gamma.h"
#include "aspect.h"

SDL_Window *window;
static SDL_GLContext context;
static float anisotropy;
#ifndef GL_TEXTURE_MAX_ANISOTROPY_EXT
#define GL_TEXTURE_MAX_ANISOTROPY_EXT 0x84FE
#define GL_MAX_TEXTURE_MAX_ANISOTROPY_EXT 0x84FF
#endif
resolution_t g_ValidResolutions[MAX_VALID_RESOLUTIONS];
int g_NumValidRes, g_bIsBigSuspended;

static void init_filtering(void) {
    cvar_t *limit = ri.Cvar_Get("r_ext_max_anisotropy", "16", CVAR_ARCHIVE | CVAR_LATCH);
    float maximum = 1.0f;
    anisotropy = 0;
    if (r_allowExtensions->integer && SDL_GL_ExtensionSupported("GL_EXT_texture_filter_anisotropic")) {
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

static void add_mode(int w, int h) {
    if (g_NumValidRes < MAX_VALID_RESOLUTIONS)
        g_ValidResolutions[g_NumValidRes++] = (resolution_t){w, h};
}

static void dimensions(void) {
    if (!SDL_GetWindowSizeInPixels(window, &glConfig.vidWidth, &glConfig.vidHeight))
        Sys_Error("Cannot read drawable size: %s", SDL_GetError());
    glConfig.windowAspect = (float)glConfig.vidWidth / glConfig.vidHeight;
    glConfig.wideScreen = glConfig.vidWidth > AliceUIWidth(glConfig.vidWidth, glConfig.vidHeight);
    glConfig.isFullscreen = (SDL_GetWindowFlags(window) & SDL_WINDOW_FULLSCREEN) != 0;
}

qboolean GLimp_ChangeMode(int mode) {
    if (mode < 0 || mode >= g_NumValidRes || !window) return qfalse;
    resolution_t res = g_ValidResolutions[mode];
    if (!SDL_SetWindowSize(window, res.width, res.height)) return qfalse;
    SDL_SyncWindow(window);
    dimensions();
    return qtrue;
}
qboolean GLimp_ChangeFullscreen(qboolean fullscreen) {
    if (!window || hidden) return qfalse;
    if (!!(SDL_GetWindowFlags(window) & SDL_WINDOW_FULLSCREEN) != !!fullscreen) {
        if (!SDL_SetWindowFullscreen(window, fullscreen) || !SDL_SyncWindow(window))
            Com_Printf("Cannot switch fullscreen: %s\n", SDL_GetError());
    }
    dimensions();
    return glConfig.isFullscreen == fullscreen;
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

// Create the OpenGL surface and present black before making the window
// visible. This also covers the windowed part of a macOS Space transition.
static void show_window(void) {
    glClearColor(0, 0, 0, 1);
    glClear(GL_COLOR_BUFFER_BIT);
    if (!SDL_GL_SwapWindow(window) || !SDL_ShowWindow(window))
        Sys_Error("Showing SDL window: %s", SDL_GetError());
}

void GLimp_Init(void) {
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
    resolution_t mode = g_ValidResolutions[index];
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 2);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 1);
    SDL_GL_SetAttribute(SDL_GL_DOUBLEBUFFER, 1);
    SDL_GL_SetAttribute(SDL_GL_DEPTH_SIZE, 24);
    SDL_GL_SetAttribute(SDL_GL_STENCIL_SIZE, 8);
    SDL_WindowFlags flags = SDL_WINDOW_OPENGL | SDL_WINDOW_HIDDEN;
    if (!hidden && start_fullscreen >= 0) {
        Cvar_Set("r_fullscreen", start_fullscreen ? "1" : "0");
        start_fullscreen = -1;
    }
    cvar_t *hidpi = ri.Cvar_Get("r_highDpi", "1", CVAR_ARCHIVE | CVAR_LATCH);
    if (!hidden) {
        flags |= SDL_WINDOW_RESIZABLE;
        if (hidpi->integer) flags |= SDL_WINDOW_HIGH_PIXEL_DENSITY;
    }
    // Start with the real windowed bounds so returning from a desktop
    // fullscreen Space restores the requested size, including on relaunch.
    window = SDL_CreateWindow("American McGee's Alice", mode.width, mode.height, flags);
    if (!window) Sys_Error("Creating SDL window: %s", SDL_GetError());
    if (!hidden) SDL_SetWindowMinimumSize(window, 320, 240);
    context = SDL_GL_CreateContext(window);
    if (!context) Sys_Error("Creating OpenGL context: %s", SDL_GetError());
    if (!hidden) show_window();
    if (!hidden && r_fullscreen->integer) {
        SDL_PumpEvents();
        if (!GLimp_ChangeFullscreen(qtrue))
            Com_Printf("Fullscreen startup deferred or denied by the window manager.\n");
    }
    // The recovered RGB screenshot and save buffers have no row padding.
    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    init_filtering();
    SDL_GL_SetSwapInterval(hidden ? 0 : r_swapInterval->integer);
    if (!hidden) SDL_StartTextInput(window);
    dimensions();
    if (!hidden) {
        Cvar_Set("r_fullscreen", glConfig.isFullscreen ? "1" : "0");
        printf("DISPLAY initial fullscreen=%d size=%dx%d density=%.3f\n", glConfig.isFullscreen,
               glConfig.vidWidth, glConfig.vidHeight, SDL_GetWindowPixelDensity(window));
    }
    glConfig.driverType = GLDRV_ICD;
    glConfig.hardwareType = GLHW_GENERIC;
    glConfig.colorBits = 24;
    SDL_GL_GetAttribute(SDL_GL_DEPTH_SIZE, &glConfig.depthBits);
    SDL_GL_GetAttribute(SDL_GL_STENCIL_SIZE, &glConfig.stencilBits);
#define GL_STRING(member, what) Q_strncpyz(glConfig.member, (const char *)glGetString(what), sizeof(glConfig.member))
    GL_STRING(renderer_string, GL_RENDERER);
    GL_STRING(version_string, GL_VERSION);
    GL_STRING(vendor_string, GL_VENDOR);
    GL_STRING(extensions_string, GL_EXTENSIONS);
#undef GL_STRING
    glConfig.maxActiveTextures = 1;
    if (r_allowExtensions->integer && r_ext_multitexture->integer) {
        glGetIntegerv(GL_MAX_TEXTURE_UNITS, &glConfig.maxActiveTextures);
        if (glConfig.maxActiveTextures > 1) {
            // Windows links only OpenGL 1.1. Resolve newer entry points
            // against the current context, and enable them as a group.
            qglActiveTextureARB = (void (APIENTRY *)(GLenum))SDL_GL_GetProcAddress("glActiveTexture");
            qglClientActiveTextureARB = (void (APIENTRY *)(GLenum))SDL_GL_GetProcAddress("glClientActiveTexture");
            qglMultiTexCoord2fARB = (void (APIENTRY *)(GLenum, GLfloat, GLfloat))
                SDL_GL_GetProcAddress("glMultiTexCoord2f");
            if (!qglActiveTextureARB || !qglClientActiveTextureARB || !qglMultiTexCoord2fARB) {
                qglActiveTextureARB = NULL;
                qglClientActiveTextureARB = NULL;
                qglMultiTexCoord2fARB = NULL;
                glConfig.maxActiveTextures = 1;
            }
        }
    }
    glConfig.textureEnvAddAvailable = r_ext_texture_env_add->integer != 0;
    qglTextureEnvCombineExists = qglActiveTextureARB && r_ext_texture_env_combine->integer;
    Targets_Init();
    glConfig.deviceSupportsGamma = WindowGamma_Init() ? qtrue : qfalse;
    printf("NATIVE GL %s | %s | %dx%d\n", glConfig.renderer_string, glConfig.version_string,
           glConfig.vidWidth, glConfig.vidHeight);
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

void GLimp_EndFrame(void) {
    Targets_Present();
    WindowGamma_Present();
    if (pending_capture[0]) {
        capture(pending_capture);
        pending_capture[0] = 0;
    }
    if (frames_left == 1 && capture_path) capture(capture_path);
    if (r_swapInterval->modified) {
        SDL_GL_SetSwapInterval(hidden ? 0 : r_swapInterval->integer);
        r_swapInterval->modified = qfalse;
    }
    if (!SDL_GL_SwapWindow(window)) Sys_Error("Swap: %s", SDL_GetError());
}

void GLimp_Shutdown(void) {
    WindowGamma_Shutdown();
    Targets_Shutdown();
    qglActiveTextureARB = NULL;
    qglClientActiveTextureARB = NULL;
    qglMultiTexCoord2fARB = NULL;
    if (context) SDL_GL_DestroyContext(context);
    if (window) SDL_DestroyWindow(window);
    context = NULL;
    window = NULL;
    memset(&glConfig, 0, sizeof(glConfig));
}

// The recovered renderer has a supported single-threaded command path.
qboolean GLimp_SpawnRenderThread(void (*function)(void)) { return qfalse; }
void GLimp_FrontEndSleep(void) {}
void *GLimp_RendererSleep(void) { return NULL; }
void GLimp_WakeRenderer(void *data) {}
void GLimp_Suspend(void) { g_bIsBigSuspended = 1; }
void GLimp_Resume(void) { g_bIsBigSuspended = 0; }
void GLimp_LogComment(char *comment) {}
