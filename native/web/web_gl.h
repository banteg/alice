#pragma once

// Desktop GL entry points with different WebGL semantics. The remaining
// legacy calls are implemented directly using SDL_opengl.h's declarations.
void WebGL_Init(void);
void WebGL_Shutdown(void);
void WebGL_ActiveTexture(GLenum texture);
void WebGL_ClientActiveTexture(GLenum texture);
void WebGL_MultiTexCoord2f(GLenum texture, GLfloat s, GLfloat t);
void WebGL_Clear(GLbitfield mask);
void WebGL_Enable(GLenum cap);
void WebGL_Disable(GLenum cap);
void WebGL_BindTexture(GLenum target, GLuint name);
void WebGL_DeleteTextures(GLsizei count, const GLuint *names);
void WebGL_TexImage2D(GLenum target, GLint level, GLint internal, GLsizei width,
                      GLsizei height, GLint border, GLenum format, GLenum type, const void *pixels);
void WebGL_DrawElements(GLenum mode, GLsizei count, GLenum type, const void *indexes);
#ifndef WEB_GL_IMPLEMENTATION
#define glClear WebGL_Clear
#define glEnable WebGL_Enable
#define glDisable WebGL_Disable
#define glBindTexture WebGL_BindTexture
#define glDeleteTextures WebGL_DeleteTextures
#define glTexImage2D WebGL_TexImage2D
#define glDrawElements WebGL_DrawElements
#endif
