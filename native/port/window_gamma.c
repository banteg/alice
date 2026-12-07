// Apply the original gamma table to the resolved image, including the HUD and
// movies. The display's calibration is never read or written.
#include "tr_local.h"
#include "host.h"
#include "window_gamma.h"

static struct {
    PFNGLCREATESHADERPROC create_shader;
    PFNGLSHADERSOURCEPROC source;
    PFNGLCOMPILESHADERPROC compile;
    PFNGLGETSHADERIVPROC shader_status;
    PFNGLDELETESHADERPROC delete_shader;
    PFNGLCREATEPROGRAMPROC create_program;
    PFNGLATTACHSHADERPROC attach;
    PFNGLLINKPROGRAMPROC link;
    PFNGLGETPROGRAMIVPROC program_status;
    PFNGLDELETEPROGRAMPROC delete_program;
    PFNGLUSEPROGRAMPROC use;
    PFNGLGETUNIFORMLOCATIONPROC location;
    PFNGLUNIFORM1IPROC uniform1i;
    PFNGLUNIFORM2FPROC uniform2f;
    GLuint program, frame, ramp;
    GLint inverse, width, height;
    byte table[256][3];
    bool identity, dirty, applied;
} tone;

static const char *shader =
    "#version 120\n"
    "uniform sampler2D image, ramp;\n"
    "uniform vec2 inverseSize;\n"
    "void main() {\n"
    "    vec4 c = texture2D(image, gl_FragCoord.xy * inverseSize);\n"
    "    vec3 u = (c.rgb * 255.0 + 0.5) / 256.0;\n"
    "    gl_FragColor = vec4(texture2D(ramp, vec2(u.r, 0.5)).r,\n"
    "                        texture2D(ramp, vec2(u.g, 0.5)).g,\n"
    "                        texture2D(ramp, vec2(u.b, 0.5)).b, c.a);\n"
    "}\n";

void WindowGamma_Shutdown(void) {
    if (tone.program) tone.delete_program(tone.program);
    if (tone.frame) glDeleteTextures(1, &tone.frame);
    if (tone.ramp) glDeleteTextures(1, &tone.ramp);
    memset(&tone, 0, sizeof(tone));
}

static void texture(GLuint name) {
    glBindTexture(GL_TEXTURE_2D, name);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
}

bool WindowGamma_Init(void) {
    if (r_ignorehwgamma->integer || !r_ext_gamma_control->integer ||
        !qglActiveTextureARB || glConfig.maxActiveTextures < 2) return false;
#define PROC(field, name) do { \
        tone.field = (__typeof__(tone.field))SDL_GL_GetProcAddress("gl" #name); \
        if (!tone.field) return false; \
    } while (0)
    PROC(create_shader, CreateShader);
    PROC(source, ShaderSource);
    PROC(compile, CompileShader);
    PROC(shader_status, GetShaderiv);
    PROC(delete_shader, DeleteShader);
    PROC(create_program, CreateProgram);
    PROC(attach, AttachShader);
    PROC(link, LinkProgram);
    PROC(program_status, GetProgramiv);
    PROC(delete_program, DeleteProgram);
    PROC(use, UseProgram);
    PROC(location, GetUniformLocation);
    PROC(uniform1i, Uniform1i);
    PROC(uniform2f, Uniform2f);
#undef PROC
    GLint ok = 0;
    GLuint frag = tone.create_shader(GL_FRAGMENT_SHADER);
    if (!frag) return false;
    tone.source(frag, 1, &shader, NULL);
    tone.compile(frag);
    tone.shader_status(frag, GL_COMPILE_STATUS, &ok);
    if (ok) {
        tone.program = tone.create_program();
        if (tone.program) {
            tone.attach(tone.program, frag);
            tone.link(tone.program);
            tone.program_status(tone.program, GL_LINK_STATUS, &ok);
        }
    }
    tone.delete_shader(frag);
    if (!tone.program || !ok) {
        WindowGamma_Shutdown();
        Com_Printf("Window gamma shader unavailable, using texture gamma\n");
        return false;
    }
    tone.use(tone.program);
    tone.uniform1i(tone.location(tone.program, "image"), 0);
    tone.uniform1i(tone.location(tone.program, "ramp"), 1);
    tone.inverse = tone.location(tone.program, "inverseSize");
    tone.use(0);
    glGenTextures(1, &tone.frame);
    glGenTextures(1, &tone.ramp);
    glPushAttrib(GL_TEXTURE_BIT);
    texture(tone.frame);
    texture(tone.ramp);
    glPopAttrib();
    tone.identity = true;
    return true;
}

void GLimp_SetGamma(unsigned char red[256], unsigned char green[256], unsigned char blue[256]) {
    tone.identity = true;
    for (int i = 0; i < 256; ++i) {
        tone.table[i][0] = red[i];
        tone.table[i][1] = green[i];
        tone.table[i][2] = blue[i];
        if (red[i] != i || green[i] != i || blue[i] != i) tone.identity = false;
    }
    tone.dirty = true;
}

void WindowGamma_Begin(void) {
    tone.applied = false;
}

// A console screenshot may read an already presented back buffer. A save
// can also read the current scene before the presentation pass has run.
void WindowGamma_ReadRGB(unsigned char *pixels, int width, int height) {
    if (!tone.program || tone.identity || tone.applied) return;
    for (int y = 0; y < height; ++y)
        for (int x = 0; x < width; ++x, pixels += 3)
            for (int c = 0; c < 3; ++c) pixels[c] = tone.table[pixels[c]][c];
}

void WindowGamma_Present(void) {
    if (!tone.program || tone.identity || tone.applied) return;
    int w = glConfig.vidWidth, h = glConfig.vidHeight;
    // The legacy backend caches its current texture unit and bindings.
    // Preserve both units, the matrices and all tests across this pass.
    glPushAttrib(GL_ALL_ATTRIB_BITS);
    glReadBuffer(GL_BACK);
    glDrawBuffer(GL_BACK);
    qglActiveTextureARB(GL_TEXTURE0_ARB);
    glBindTexture(GL_TEXTURE_2D, tone.frame);
    if (tone.width != w || tone.height != h) {
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE, NULL);
        if (glGetError() != GL_NO_ERROR) {
            glPopAttrib();
            Com_Printf("Window gamma texture unavailable at %dx%d\n", w, h);
            return;
        }
        tone.width = w;
        tone.height = h;
    }
    glCopyTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 0, 0, w, h);
    qglActiveTextureARB(GL_TEXTURE1_ARB);
    glBindTexture(GL_TEXTURE_2D, tone.ramp);
    if (tone.dirty) {
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGB8, 256, 1, 0, GL_RGB, GL_UNSIGNED_BYTE, tone.table);
        tone.dirty = false;
    }
    glDisable(GL_BLEND);
    glDisable(GL_CULL_FACE);
    glDisable(GL_SCISSOR_TEST);
    glDisable(GL_ALPHA_TEST);
    glDisable(GL_STENCIL_TEST);
    glDisable(GL_DEPTH_TEST);
    glDisable(GL_DITHER);
    glDisable(GL_CLIP_PLANE0);
    glColorMask(1, 1, 1, 1);
    glPolygonMode(GL_FRONT_AND_BACK, GL_FILL);
    glViewport(0, 0, w, h);
    glMatrixMode(GL_PROJECTION);
    glPushMatrix();
    glLoadIdentity();
    glMatrixMode(GL_MODELVIEW);
    glPushMatrix();
    glLoadIdentity();
    tone.use(tone.program);
    tone.uniform2f(tone.inverse, 1.0f / w, 1.0f / h);
    glRecti(-1, -1, 1, 1);
    tone.use(0);
    glPopMatrix();
    glMatrixMode(GL_PROJECTION);
    glPopMatrix();
    glPopAttrib();
    tone.applied = true;
}
