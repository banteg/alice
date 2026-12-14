// The worker owns the OffscreenCanvas. Its drawing buffer is the engine
// resolution, independent of the CSS size or browser fullscreen state.
#include "tr_local.h"
#include "host.h"
#include "aspect.h"
#include <emscripten.h>
#include <emscripten/html5_webgl.h>

SDL_Window *window;

EM_JS(void, resize_canvas, (int width, int height), {
    Module['canvas'].width = width;
    Module['canvas'].height = height;
    postMessage({type:'size', width, height});
});

qboolean GLimp_ChangeMode(int mode) {
    if (mode < 0 || mode >= g_NumValidRes) return qfalse;
    resolution_t res = g_ValidResolutions[mode];
    glConfig.vidWidth = res.width;
    glConfig.vidHeight = res.height;
    glConfig.windowAspect = (float)res.width / res.height;
    glConfig.wideScreen = res.width > AliceUIWidth(res.width, res.height);
    resize_canvas(res.width, res.height);
    return qtrue;
}

qboolean GLimp_ChangeFullscreen(qboolean fullscreen) { return !fullscreen; }

void GLimp_Init(void) {
    GLimp_ChangeMode(DisplayModes());
    Cvar_Set("r_fullscreen", "0");
    WebGL_Init();
    InitFiltering(emscripten_webgl_enable_extension(emscripten_webgl_get_current_context(),
                                                   "EXT_texture_filter_anisotropic"));
    glConfig.driverType = GLDRV_ICD;
    glConfig.hardwareType = GLHW_GENERIC;
    glConfig.colorBits = 24;
    glGetIntegerv(GL_DEPTH_BITS, &glConfig.depthBits);
    glGetIntegerv(GL_STENCIL_BITS, &glConfig.stencilBits);
    Q_strncpyz(glConfig.renderer_string, (const char *)glGetString(GL_RENDERER), sizeof(glConfig.renderer_string));
    Q_strncpyz(glConfig.version_string, (const char *)glGetString(GL_VERSION), sizeof(glConfig.version_string));
    Q_strncpyz(glConfig.vendor_string, (const char *)glGetString(GL_VENDOR), sizeof(glConfig.vendor_string));
    glConfig.maxActiveTextures = 1;
    if (r_allowExtensions->integer && r_ext_multitexture->integer) {
        qglActiveTextureARB = WebGL_ActiveTexture;
        qglClientActiveTextureARB = WebGL_ClientActiveTexture;
        qglMultiTexCoord2fARB = WebGL_MultiTexCoord2f;
        glConfig.maxActiveTextures = 2;
    }
    qglTextureEnvCombineExists = qglActiveTextureARB && r_ext_texture_env_combine->integer;
    glConfig.textureEnvAddAvailable = r_ext_texture_env_add->integer != 0;
    printf("NATIVE GL %s | %s | %dx%d\n", glConfig.renderer_string, glConfig.version_string,
           glConfig.vidWidth, glConfig.vidHeight);
}

void GLimp_EndFrame(void) { CaptureFrame(); }
void GLimp_Shutdown(void) {
    WebGL_Shutdown();
    qglActiveTextureARB = NULL;
    qglClientActiveTextureARB = NULL;
    qglMultiTexCoord2fARB = NULL;
    memset(&glConfig, 0, sizeof(glConfig));
}

// Leave software gamma correction to the renderer.
void GLimp_SetGamma(byte red[256], byte green[256], byte blue[256]) {}
void Targets_DrawBuffer(GLenum buffer) {}
void Targets_Viewport(GLint x, GLint y, GLsizei w, GLsizei h) { glViewport(x, y, w, h); }
void Targets_Scissor(GLint x, GLint y, GLsizei w, GLsizei h) { glScissor(x, y, w, h); }

void Targets_ReadPixels(GLint x, GLint y, GLsizei w, GLsizei h,
                        GLenum format, GLenum type, void *pixels) {
    // WebGL permits RGBA readback. Save thumbnails need tightly packed RGB.
    if (format == GL_RGB && type == GL_UNSIGNED_BYTE) {
        size_t count = (size_t)w * h;
        byte *rgba = malloc(count * 4);
        if (!rgba) Sys_Error("Allocating WebGL readback");
        glReadPixels(x, y, w, h, GL_RGBA, type, rgba);
        for (size_t i = 0; i < count; ++i) memcpy((byte *)pixels + 3*i, rgba + 4*i, 3);
        free(rgba);
    } else if (format == GL_DEPTH_COMPONENT) {
        // Optional r_flares and r_measureOverdraw require desktop reads.
        memset(pixels, 0, (size_t)w * h * sizeof(float));
    } else if (format == GL_STENCIL_INDEX) {
        memset(pixels, 0, (size_t)w * h);
    } else glReadPixels(x, y, w, h, format, type, pixels);
}
