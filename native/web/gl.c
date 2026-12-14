// Fixed function subset used by the recovered renderer. Assemble the legacy
// client arrays and immediate vertices into one stream format for WebGL 2.
#define GL_GLEXT_PROTOTYPES 1
#define WEB_GL_IMPLEMENTATION
#include "tr_local.h"
#include <stdbool.h>

typedef struct {
    float xyz[3], uv[2][2];
    byte color[4];
} Vertex;

typedef struct {
    const byte *data;
    int stride;
    bool enabled;
} Array;

typedef struct {
    float values[16];
} Matrix;

typedef struct {
    Matrix stack[16];
    int top;
} MatrixStack;

static struct {
    GLuint program, vbo, ibo;
    GLint mv, projection, stages, test, fog, clip;
    MatrixStack model, proj, *active;
    Array xyz, color, uv[2];
    int unit, client;
    bool textured[2], alpha, fogged, clipped;
    GLenum env[2], alphaFunc;
    float alphaRef, fogColor[4], fogEnd, plane[4];
    Vertex current;
    GLenum primitive;
    int count;
    GLuint textures[1024 + MAX_DRAWIMAGES];
} state;

static Vertex vertices[SHADER_MAX_VERTEXES];
static glIndex_t indices[SHADER_MAX_INDEXES];

static const char vertex_shader[] =
    "#version 300 es\n"
    "layout(location=0) in vec3 pos;\n"
    "layout(location=1) in vec4 coords;\n"
    "layout(location=2) in vec4 color;\n"
    "uniform mat4 mv, projection;\n"
    "uniform vec4 plane;\n"
    "out vec4 uv, primary;\n"
    "out vec2 distanceTo;\n"
    "void main() {\n"
    "  vec4 eye = mv * vec4(pos, 1.0);\n"
    "  gl_Position = projection * eye;\n"
    "  distanceTo = vec2(abs(eye.z), dot(plane, eye));\n"
    "  uv = coords; primary = color;\n"
    "}\n";

static const char fragment_shader[] =
    "#version 300 es\n"
    "precision highp float;\n"
    "in vec4 uv, primary;\n"
    "in vec2 distanceTo;\n"
    "uniform sampler2D base, detail;\n"
    "uniform ivec2 stages;\n"
    "uniform vec2 test;\n"
    "uniform vec4 fog;\n"
    "out vec4 result;\n"
    "vec4 applyStage(int op, vec4 prev, vec4 tex) {\n"
    "  if (op == 2) return tex;\n"
    "  if (op == 3) return vec4(min(prev.rgb + tex.rgb, vec3(1.0)), prev.a * tex.a);\n"
    "  if (op == 4) return vec4(mix(prev.rgb, tex.rgb, tex.a), prev.a);\n"
    "  if (op == 5) return vec4(mix(tex.rgb, primary.rgb, primary.a), prev.a * tex.a);\n"
    "  return prev * tex;\n"
    "}\n"
    "void main() {\n"
    "  if (distanceTo.y < 0.0) discard;\n"
    "  vec4 c = primary;\n"
    "  if (stages.x != 0) c = applyStage(stages.x, c, texture(base, uv.xy));\n"
    "  if (stages.y != 0) c = applyStage(stages.y, c, texture(detail, uv.zw));\n"
    "  int f = int(test.x);\n"
    "  if ((f == 1 && c.a >= test.y) || (f == 2 && c.a != test.y) ||\n"
    "      (f == 3 && c.a > test.y) || (f == 4 && c.a <= test.y) ||\n"
    "      (f == 5 && c.a == test.y) || (f == 6 && c.a < test.y)) discard;\n"
    "  result = vec4(mix(c.rgb, fog.rgb, min(distanceTo.x * fog.a, 1.0)), c.a);\n"
    "}\n";

static void attach(GLenum type, const char *source) {
    GLuint shader = glCreateShader(type);
    glShaderSource(shader, 1, &source, NULL);
    glCompileShader(shader);
    GLint ok;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &ok);
    if (!ok) {
        char error[2048];
        glGetShaderInfoLog(shader, sizeof(error), NULL, error);
        Sys_Error("WebGL shader: %s", error);
    }
    glAttachShader(state.program, shader);
    glDeleteShader(shader);
}

void WebGL_Init(void) {
    state.program = glCreateProgram();
    attach(GL_VERTEX_SHADER, vertex_shader);
    attach(GL_FRAGMENT_SHADER, fragment_shader);
    glLinkProgram(state.program);
    GLint ok;
    glGetProgramiv(state.program, GL_LINK_STATUS, &ok);
    if (!ok) {
        char error[2048];
        glGetProgramInfoLog(state.program, sizeof(error), NULL, error);
        Sys_Error("WebGL program: %s", error);
    }
    glUseProgram(state.program);
    state.mv = glGetUniformLocation(state.program, "mv");
    state.projection = glGetUniformLocation(state.program, "projection");
    state.stages = glGetUniformLocation(state.program, "stages");
    state.test = glGetUniformLocation(state.program, "test");
    state.fog = glGetUniformLocation(state.program, "fog");
    state.clip = glGetUniformLocation(state.program, "plane");
    glUniform1i(glGetUniformLocation(state.program, "detail"), 1);
    glGenBuffers(1, &state.vbo);
    glGenBuffers(1, &state.ibo);
    glBindBuffer(GL_ARRAY_BUFFER, state.vbo);
    glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, state.ibo);
    for (int i = 0; i < 3; ++i) glEnableVertexAttribArray(i);
    glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, sizeof(Vertex), NULL);
    glVertexAttribPointer(1, 4, GL_FLOAT, GL_FALSE, sizeof(Vertex), (void *)offsetof(Vertex, uv));
    glVertexAttribPointer(2, 4, GL_UNSIGNED_BYTE, GL_TRUE, sizeof(Vertex), (void *)offsetof(Vertex, color));
    glMatrixMode(GL_PROJECTION);
    glLoadIdentity();
    glMatrixMode(GL_MODELVIEW);
    glLoadIdentity();
    glColor4f(1, 1, 1, 1);
    glActiveTexture(GL_TEXTURE0);
    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
}

void WebGL_Shutdown(void) {
    glDeleteTextures(sizeof(state.textures) / sizeof(GLuint), state.textures);
    glDeleteBuffers(1, &state.vbo);
    glDeleteBuffers(1, &state.ibo);
    glUseProgram(0);
    glDeleteProgram(state.program);
    memset(&state, 0, sizeof(state));
}

// This renderer only needs the projection and model-view stacks. Its portal
// plane is set with the orthogonal s_flipMatrix as the current model-view.
static float *top(MatrixStack *m) { return m->stack[m->top].values; }
void glMatrixMode(GLenum mode) { state.active = mode == GL_PROJECTION ? &state.proj : &state.model; }
void glLoadMatrixf(const GLfloat *m) { memcpy(top(state.active), m, sizeof(Matrix)); }
void glLoadIdentity(void) {
    glLoadMatrixf((float[16]){1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1});
}
void glPushMatrix(void) {
    MatrixStack *m = state.active;
    if (m->top >= 15) Sys_Error("WebGL matrix stack overflow");
    m->stack[m->top + 1] = m->stack[m->top];
    ++m->top;
}
void glPopMatrix(void) {
    if (!state.active->top) Sys_Error("WebGL matrix stack underflow");
    --state.active->top;
}
void glTranslatef(GLfloat x, GLfloat y, GLfloat z) {
    float *m = top(state.active);
    for (int i = 0; i < 4; ++i) m[12+i] += x*m[i] + y*m[4+i] + z*m[8+i];
}
void glOrtho(GLdouble l, GLdouble r, GLdouble b, GLdouble t, GLdouble n, GLdouble f) {
    glTranslatef(-(r+l)/(r-l), -(t+b)/(t-b), -(f+n)/(f-n));
    float *m = top(state.active);
    for (int i = 0; i < 4; ++i) {
        m[i] *= 2/(r-l);
        m[4+i] *= 2/(t-b);
        m[8+i] *= -2/(f-n);
    }
}
void glClipPlane(GLenum plane, const GLdouble *p) {
    float *m = top(&state.model);
    for (int i = 0; i < 4; ++i)
        state.plane[i] = m[i]*p[0] + m[i+4]*p[1] + m[i+8]*p[2] + m[i+12]*p[3];
}
void glDepthRange(GLclampd n, GLclampd f) { glDepthRangef(n, f); }
void glClearDepth(GLclampd depth) { glClearDepthf(depth); }
// Some views preserve every buffer. Firefox warns on each empty clear.
void WebGL_Clear(GLbitfield mask) { if (mask) glClear(mask); }
void glAlphaFunc(GLenum func, GLclampf ref) { state.alphaFunc = func; state.alphaRef = ref; }
void glFogfv(GLenum name, const GLfloat *v) {
    if (name == GL_FOG_COLOR) memcpy(state.fogColor, v, sizeof(state.fogColor));
}
void glFogf(GLenum name, GLfloat v) { if (name == GL_FOG_END) state.fogEnd = v; }

static void set_cap(GLenum cap, bool enable) {
    switch (cap) {
    case GL_TEXTURE_2D: state.textured[state.unit] = enable; break;
    case GL_FOG: state.fogged = enable; break;
    case GL_ALPHA_TEST: state.alpha = enable; break;
    case GL_CLIP_PLANE0: state.clipped = enable; break;
    case GL_LINE_STIPPLE: break;
    default: if (enable) glEnable(cap); else glDisable(cap); break;
    }
}
void WebGL_Enable(GLenum cap) { set_cap(cap, true); }
void WebGL_Disable(GLenum cap) { set_cap(cap, false); }

void WebGL_ActiveTexture(GLenum texture) {
    state.unit = texture - GL_TEXTURE0;
    glActiveTexture(texture);
}
void WebGL_ClientActiveTexture(GLenum texture) { state.client = texture - GL_TEXTURE0; }
void glTexEnvf(GLenum target, GLenum name, GLfloat value) {
    if (name == GL_TEXTURE_ENV_MODE) state.env[state.unit] = (int)value;
}
static int stage(int unit) {
    if (!state.textured[unit]) return 0;
    switch (state.env[unit]) {
    case GL_REPLACE: return 2;
    case GL_ADD: return 3;
    case GL_DECAL: return 4;
    case GL_COMBINE_ARB: return 5;
    default: return 1;
    }
}

// R_CreateImage assigns its own GL names. WebGL requires generated objects.
void WebGL_BindTexture(GLenum target, GLuint name) {
    if (name >= sizeof(state.textures) / sizeof(GLuint)) Sys_Error("Bad texture number %u", name);
    if (name && !state.textures[name]) glGenTextures(1, &state.textures[name]);
    glBindTexture(target, state.textures[name]);
}
void WebGL_DeleteTextures(GLsizei count, const GLuint *names) {
    for (int i = 0; i < count; ++i) {
        GLuint name = names[i];
        if (name < sizeof(state.textures) / sizeof(GLuint) && state.textures[name]) {
            glDeleteTextures(1, &state.textures[name]);
            state.textures[name] = 0;
        }
    }
}
void WebGL_TexImage2D(GLenum target, GLint level, GLint internal, GLsizei w, GLsizei h,
                      GLint border, GLenum format, GLenum type, const void *pixels) {
    // Desktop RGB storage discards the fourth byte. In particular the RoQ
    // decoder leaves it zero. WebGL requires matching source and storage formats.
    if (internal == 3 || internal == GL_RGB5 || internal == GL_RGB8) {
        size_t count = (size_t)w * h;
        byte *rgb = malloc(3 * count);
        if (!rgb) Sys_Error("Allocating WebGL texture");
        for (size_t i = 0; i < count; ++i)
            memcpy(rgb + 3*i, (const byte *)pixels + 4*i, 3);
        glTexImage2D(target, level, GL_RGB, w, h, 0, GL_RGB, type, rgb);
        free(rgb);
    } else glTexImage2D(target, level, GL_RGBA, w, h, 0, format, type, pixels);
}

static void prepare(int count) {
    glUniformMatrix4fv(state.mv, 1, GL_FALSE, top(&state.model));
    glUniformMatrix4fv(state.projection, 1, GL_FALSE, top(&state.proj));
    glUniform2i(state.stages, stage(0), stage(1));
    glUniform2f(state.test, state.alpha ? state.alphaFunc - GL_NEVER : 0, state.alphaRef);
    float scale = state.fogged && state.fogEnd > 0 ? 1 / state.fogEnd : 0;
    glUniform4f(state.fog, state.fogColor[0], state.fogColor[1], state.fogColor[2], scale);
    if (state.clipped) glUniform4fv(state.clip, 1, state.plane);
    else glUniform4f(state.clip, 0, 0, 0, 0);
    glBufferData(GL_ARRAY_BUFFER, count * sizeof(Vertex), vertices, GL_STREAM_DRAW);
}

static void indexed(GLenum mode, int count, const glIndex_t *indexes) {
    glBufferData(GL_ELEMENT_ARRAY_BUFFER, count * sizeof(*indexes), indexes, GL_STREAM_DRAW);
    glDrawElements(mode, count, GL_INDEX_TYPE, NULL);
}

void glVertexPointer(GLint size, GLenum type, GLsizei stride, const void *ptr) {
    state.xyz = (Array){ptr, stride ? stride : 3 * sizeof(float), true};
}
void glColorPointer(GLint size, GLenum type, GLsizei stride, const void *ptr) {
    state.color.data = ptr;
    state.color.stride = stride ? stride : 4;
}
void glTexCoordPointer(GLint size, GLenum type, GLsizei stride, const void *ptr) {
    Array *a = &state.uv[state.client];
    a->data = ptr;
    a->stride = stride ? stride : 2 * sizeof(float);
}
static void client_state(GLenum array, bool on) {
    if (array == GL_COLOR_ARRAY) state.color.enabled = on;
    if (array == GL_TEXTURE_COORD_ARRAY) state.uv[state.client].enabled = on;
}
void glEnableClientState(GLenum array) { client_state(array, true); }
void glDisableClientState(GLenum array) { client_state(array, false); }

static void read_vertex(Vertex *v, unsigned int i) {
    *v = state.current;
    memcpy(v->xyz, state.xyz.data + i * state.xyz.stride, sizeof(v->xyz));
    if (state.color.enabled) memcpy(v->color, state.color.data + i * state.color.stride, 4);
    for (int t = 0; t < 2; ++t) {
        const Array *a = &state.uv[t];
        if (state.textured[t] && a->enabled) memcpy(v->uv[t], a->data + i * a->stride, sizeof(v->uv[t]));
    }
}
void WebGL_DrawElements(GLenum mode, GLsizei count, GLenum type, const void *data) {
    if (count <= 0) return;
    const glIndex_t *indexes = data;
    glIndex_t last = 0;
    for (int i = 0; i < count; ++i) if (indexes[i] > last) last = indexes[i];
    if (type != GL_INDEX_TYPE || last >= SHADER_MAX_VERTEXES) Sys_Error("Bad WebGL index");
    for (unsigned i = 0; i <= last; ++i) read_vertex(&vertices[i], i);
    prepare(last + 1);
    indexed(mode, count, indexes);
}

void WebGL_MultiTexCoord2f(GLenum texture, GLfloat s, GLfloat t) {
    float *uv = state.current.uv[texture - GL_TEXTURE0];
    uv[0] = s;
    uv[1] = t;
}
void glTexCoord2f(GLfloat s, GLfloat t) { WebGL_MultiTexCoord2f(GL_TEXTURE0, s, t); }
void glTexCoord2fv(const GLfloat *v) { glTexCoord2f(v[0], v[1]); }
static byte channel(float v) { return (byte)(fminf(fmaxf(v, 0), 1) * 255 + 0.5f); }
void glColor4f(GLfloat r, GLfloat g, GLfloat b, GLfloat a) {
    glColor4ubv((byte[]){channel(r), channel(g), channel(b), channel(a)});
}
void glColor4ubv(const GLubyte *v) { memcpy(state.current.color, v, 4); }
void glColor3f(GLfloat r, GLfloat g, GLfloat b) { glColor4f(r, g, b, 1); }
void glColor3fv(const GLfloat *v) { glColor3f(v[0], v[1], v[2]); }
void glBegin(GLenum primitive) {
    state.primitive = primitive;
    state.count = 0;
}
static Vertex *append(void) {
    if (state.count >= SHADER_MAX_VERTEXES) Sys_Error("Too many immediate vertices");
    return &vertices[state.count++];
}
void glArrayElement(GLint i) { read_vertex(append(), i); }
void glVertex3fv(const GLfloat *v) {
    Vertex *out = append();
    *out = state.current;
    memcpy(out->xyz, v, sizeof(out->xyz));
}
void glVertex3f(GLfloat x, GLfloat y, GLfloat z) { glVertex3fv((float[]){x, y, z}); }
void glVertex2f(GLfloat x, GLfloat y) { glVertex3f(x, y, 0); }
void glVertex2i(GLint x, GLint y) { glVertex3f(x, y, 0); }
void glEnd(void) {
    if (!state.count) return;
    prepare(state.count);
    if (state.primitive == GL_QUADS) {
        int n = 0;
        for (int i = 0; i + 3 < state.count; i += 4) {
            indices[n++] = i; indices[n++] = i+1; indices[n++] = i+2;
            indices[n++] = i; indices[n++] = i+2; indices[n++] = i+3;
        }
        indexed(GL_TRIANGLES, n, indices);
    } else {
        glDrawArrays(state.primitive == GL_POLYGON ? GL_TRIANGLE_FAN : state.primitive, 0, state.count);
    }
}

// These desktop-only modes are used for diagnostic overlays. Texture edges
// are already clamped by the renderer, so no border color is needed.
void glTexParameterfv(GLenum target, GLenum pname, const GLfloat *params) {}
void glLineStipple(GLint factor, GLushort pattern) {}
void glPolygonMode(GLenum face, GLenum mode) {}
void glShadeModel(GLenum mode) {}
void glCallList(GLuint list) {}
