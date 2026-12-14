// The original renderer owns drawing, state, textures, shaders, and the HUD.
// This boundary creates a compatibility context and presents the back buffer.
#include "tr_local.h"
#include "host.h"
#include "window_gamma.h"
#include "aspect.h"

SDL_Window *window;
static SDL_GLContext context;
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

// Create the OpenGL surface and present black before making the window
// visible. This also covers the windowed part of a macOS Space transition.
static void show_window(void) {
    glClearColor(0, 0, 0, 1);
    glClear(GL_COLOR_BUFFER_BIT);
    if (!SDL_GL_SwapWindow(window) || !SDL_ShowWindow(window))
        Sys_Error("Showing SDL window: %s", SDL_GetError());
}

void GLimp_Init(void) {
    int index = DisplayModes();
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
    InitFiltering(SDL_GL_ExtensionSupported("GL_EXT_texture_filter_anisotropic"));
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

void GLimp_EndFrame(void) {
    Targets_Present();
    WindowGamma_Present();
    CaptureFrame();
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
