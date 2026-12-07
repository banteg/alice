// Test a diagonal across pixel centers, with a clipped edge and known depth
// and stencil values, before the normal frame overwrites the back buffer.
static void probe_targets(void) {
    glPushAttrib(GL_ALL_ATTRIB_BITS);
    glMatrixMode(GL_PROJECTION);
    glPushMatrix();
    glLoadIdentity();
    glOrtho(0, 16, 0, 16, -1, 1);
    glMatrixMode(GL_MODELVIEW);
    glPushMatrix();
    glLoadIdentity();
    glDisable(GL_TEXTURE_2D);
    glDisable(GL_ALPHA_TEST);
    glDisable(GL_BLEND);
    glDisable(GL_CULL_FACE);
    glDisable(GL_STENCIL_TEST);
    glEnable(GL_DEPTH_TEST);
    glDepthMask(GL_TRUE);
    glDepthFunc(GL_ALWAYS);
    glStencilMask(255);
    glColorMask(1, 1, 1, 1);
    glClearColor(0, 0, 0, 0);
    glClearDepth(1);
    glClearStencil(53);
    Targets_Viewport(0, 0, 16, 16);
    glEnable(GL_SCISSOR_TEST);
    Targets_Scissor(0, 0, 16, 16);
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT | GL_STENCIL_BUFFER_BIT);
    Targets_Scissor(2, 0, 14, 16);
    glColor4f(1, 1, 1, 1);
    glBegin(GL_TRIANGLES);
    glVertex2i(0, 0);
    glVertex2i(16, 0);
    glVertex2i(0, 16);
    glEnd();
    byte pixels[16][16][4] = {0}, stencil = 0;
    GLfloat depth = 0;
    Targets_ReadPixels(0, 0, 16, 16, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
    Targets_ReadPixels(4, 4, 1, 1, GL_DEPTH_COMPONENT, GL_FLOAT, &depth);
    Targets_ReadPixels(4, 4, 1, 1, GL_STENCIL_INDEX, GL_UNSIGNED_BYTE, &stencil);
    glPopMatrix();
    glMatrixMode(GL_PROJECTION);
    glPopMatrix();
    glPopAttrib();
    printf("EDGE clipped=%d inside=%d edge=%d outside=%d depth=%.4f stencil=%d error=%u\n",
           pixels[4][0][0], pixels[4][4][0], pixels[7][8][0], pixels[12][12][0],
           depth, stencil, glGetError());
}
