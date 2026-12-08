"""Checked display adaptations for the native port of the 4:3 game."""

# UI widgets, fonts, clipping, and relative mouse input share one coordinate
# system. Translate to the center of the drawable only at the viewport boundary.
UI_WINDOWS = """static void UI_Window(int x, int y, int w, int h, float left, float right,
                      float bottom, float top, float nearZ, float farZ) {
    re.Set2DWindow(uii.vidX + x, y, w, h, left, right, bottom, top, nearZ, farZ);
}

static void UI_Scissor(int x, int y, int w, int h) {
    re.Scissor(uii.vidX + x, y, w, h);
}

"""


def widescreen(path, s, replace):
    def patch(old, new, count=1):
        nonlocal s
        s = replace(s, old, new, count)

    if path in (
        "cgame/cg_view.c",
        "cgame/cg_drawtools.cpp",
        "qcommon/cl_input.c",
        "qcommon/cl_ui.cpp",
        "renderer/tr_draw.c",
        "renderer/tr_init.c",
    ):
        s = '#include "aspect.h"\n' + s
    if path in ("qcommon/common.c", "cgame/cg_main.c"):
        # The menu can open before the client module is loaded.
        get = 'Cvar_Get( "cg_camerascale", "0.2", CVAR_ARCHIVE );'
        init = 'Cvar_Get( "cg_letterbox", "1", CVAR_ARCHIVE );'
        if path == "cgame/cg_main.c":
            init = "cg_letterbox = cgi." + init
        else:
            init += '\n\tCvar_Get( "ui_consoleHUD", "0", CVAR_ARCHIVE );'
            init += '\n\tCvar_Get( "ui_scaleCursor", "1", CVAR_ARCHIVE );'
        patch(get, get + "\n\t" + init)
    if path in ("cgame/cg_main.c", "cgame/cg_local.h"):
        patch("cvar_t *cg_camerascale;", "cvar_t *cg_camerascale, *cg_letterbox;")
    if path == "cgame/cg_view.c":
        # Adapt the interpolated camera once, before water and drug effects.
        # VorpalFix tightens the cinematic angle when the bars are off. Keep
        # that adjustment local to this view so it can't leak into gameplay.
        patch(
            "fov_x = cg.camera_fov;",
            """fov_x = AliceHorizontalFov(cg.camera_fov, cg.refdef.width, cg.refdef.height);
    if (!cg_letterbox->integer && (cg.snap->ps.stats[STAT_CINEMATIC] & 1))
        fov_x /= 1.11f;""",
        )
    if path == "cgame/cg_drawtools.cpp":
        # The pause icon is drawn into the centered 2D window.
        patch(
            "xscale = cgs.glconfig.vidWidth / 640.0;",
            "int canvas = AliceUIWidth(cgs.glconfig.vidWidth, cgs.glconfig.vidHeight);\n"
            "\txscale = canvas / 640.0;",
        )
        patch("x = ( cgs.glconfig.vidWidth / 2 )", "x = ( canvas / 2 )")
    if path == "common/uiwidget3d.h":
        patch("int      vidWidth;", "int      vidWidth, vidX, screenWidth;")
    if path == "qcommon/cl_ui.cpp":
        patch(
            "uii.vidWidth = cls.glconfig.vidWidth;",
            """uii.screenWidth = cls.glconfig.vidWidth;
    uii.vidWidth = AliceUIWidth(uii.screenWidth, uii.vidHeight);
    uii.vidX = AliceUILeft(uii.screenWidth, uii.vidHeight);""",
        )
        imports = "void CL_FillUIImports( void ) {"
        patch(imports, UI_WINDOWS + imports)
        patch("uii.Scissor = re.Scissor;", "uii.Scissor = UI_Scissor;")
        patch("uii.Set2DWindow = re.Set2DWindow;", "uii.Set2DWindow = UI_Window;")
        # The difficulty buttons can start the movie while the menu is
        # still sliding in. Finish that dismissal even with input locked.
        patch(
            "if ( currentMenu->m_name == name ) {\n\t\t\tUI_ForceMenuOff( qfalse );",
            "if ( currentMenu->m_name == name ) {\n"
            "\t\t\tUI_ForceMenuOff( cls.state == CA_CINEMATIC ? qtrue : qfalse );",
        )
        # Dialogs and the console are children of the same centered window.
        patch("( cls.glconfig.vidWidth - width ) >> 1", "( uii.vidWidth - width ) >> 1")
        patch("w = cls.glconfig.vidWidth - 50;", "w = uii.vidWidth - 50;")
        patch(
            "SetHighestFloat( pos[0], cls.glconfig.vidWidth );",
            "SetHighestFloat( pos[0], uii.vidWidth );",
        )
        for prefix in ("view3d->setFrame( UIRect2D(", "view3d->InitFrame( NULL,"):
            patch(
                prefix + " 0, 0, cls.glconfig.vidWidth,",
                prefix + " 0, 0, uii.vidWidth,",
            )
        patch("right = view3d->getFrame().getMaxX()", "right = cls.glconfig.vidWidth")
        patch(
            "re.Set2DWindow( 0, 0, cls.glconfig.vidWidth, cls.glconfig.vidHeight, "
            "0, cls.glconfig.vidWidth, cls.glconfig.vidHeight, 0, -1, 1 );\n"
            "\tre.Scissor( 0, 0, cls.glconfig.vidWidth, cls.glconfig.vidHeight );",
            "re.SetFull2DWindow(qfalse);",
        )
        # A full menu can cover the previous 3D view without clearing its sides.
        patch(
            "if ( currentMenu && currentMenu->getFullscreen() ) {\n\t\tintro_stage.stage",
            "if ( currentMenu && currentMenu->getFullscreen() ) {\n"
            "\t\tif (uii.vidWidth < uii.screenWidth) UI_ClearBackground();\n"
            "\t\tintro_stage.stage",
        )
    if path == "qcommon/cl_input.c":
        patch(
            "if ( cl.guiMouseX > cls.glconfig.vidWidth ) {\n"
            "\t\t\tcl.guiMouseX = cls.glconfig.vidWidth;",
            """int limit = AliceUIWidth(cls.glconfig.vidWidth, cls.glconfig.vidHeight);
        if (cl.guiMouseX > limit) {
            cl.guiMouseX = limit;""",
        )
    if path == "common/uiwindowmanager.cpp":
        # Pointer coordinates are already canvas pixels. The original zero
        # width lets the renderer use the unscaled image at every resolution.
        patch(
            "void UIWindowManager::UpdateViews( void ) {",
            'extern "C" bool PadNavigatingMenu(void);\nvoid UIWindowManager::UpdateViews( void ) {',
        )
        patch(
            "if ( m_cursor && m_showcursor && uii.guiMouse ) {",
            """if (m_cursor && m_showcursor && uii.guiMouse && !PadNavigatingMenu() &&
        !(menuManager.CurrentMenu() && menuManager.CurrentMenu()->m_name == "title")) {""",
        )
        patch(
            "DrawPicStretched( x, y, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, m_cursor->hMat );",
            """float scale = 1.0f;
        if (UI_GetCvarInt("ui_scaleCursor", 1)) {
            scale = uii.screenWidth / 640.0f;
            if (scale > uii.vidHeight / 480.0f) scale = uii.vidHeight / 480.0f;
        }
        int w = (int)(uii.GetShaderWidth(m_cursor->hMat) * scale);
        int h = (int)(uii.GetShaderHeight(m_cursor->hMat) * scale);
        DrawPicStretched(x, y, w, h, 0, 0, 1, 1, m_cursor->hMat);""",
        )
    if path == "common/uiwidget.cpp":
        # Motion interpolates widget frames before setFrame scales them.
        # Use the same logical edges on every display, including slide-out.
        start = s.index("void UIWidget::ResetMotion( int type ) {")
        motion = s[start : s.index("UIWidget *UIWidget::getNextSibling", start)]
        logical = replace(motion, "uii.vidWidth", "640.0f", 4)
        patch(motion, replace(logical, "uii.vidHeight", "480.0f", 4))
    if path == "common/uiwidget3d.cpp":
        # Preserve the original 101-tick blink at the authored 20 Hz even
        # when the title model is drawn more than once per frame.
        patch("\tstatic int  toggle;\n", "")
        patch(
            "toggle++;\n\tif ( toggle > 100 ) {\n\t\ttoggle = 0;\n\t}",
            """if ((unsigned int)surfnum >= MAX_MODEL_SURFACES)
        return uii.AddRefEntityToScene( &ent );
    const unsigned int blinkTime = (unsigned int)uii.GetRealTime();
    const unsigned int toggle = (blinkTime / 50u) % 101u;""",
        )
        # The vial and foldout models use a signed displacement from the
        # center. Preserve the authored scale and attach each to its own edge.
        patch(
            "return uii.DrawModel( uii.vidWidth / 640.0 * m_posX, uii.vidHeight / 480.0 * m_posY,",
            """int edge = m_posX < 0 ? -uii.vidX :
               m_posX > 0 ? uii.screenWidth - uii.vidWidth - uii.vidX : 0;
    float x = edge + uii.vidWidth / 640.0 * m_posX;
    float y = uii.vidHeight / 480.0 * m_posY;
    if (uii.screenWidth > uii.vidWidth && atoi(uii.Cvar_Get("ui_consoleHUD", "0"))) {
        // At 16:9 the console vials sit one seventeenth of the screen in.
        float aspect = (float)uii.screenWidth / uii.vidHeight;
        float inset = uii.screenWidth * aspect / (17.0f * (16.0f / 9.0f));
        if (x < 0) x += inset;
        else if (x > 0) x -= inset;
        y -= uii.vidHeight / 10.0f;
    }
    return uii.DrawModel( x, y,""",
        )
        patch(
            "setupRefdef( 0, 0, uii.vidWidth,",
            "setupRefdef( uii.vidX, 0, uii.vidWidth,",
        )
    if path == "common/fakkinventory.cpp":
        patch("refdef.x = (int)x;", "refdef.x = uii.vidX + (int)x;")
    if path == "qcommon/cl_uiview3d.cpp":
        # Saving displays an image via locationprint. Leave text and other
        # locationprint images in the normal, centered UI coordinate system.
        patch(
            "re.DrawStretchPic( px, py, w, h, 0, 0, 1, 1, m_print_mat->hMat );",
            """bool inset = cls.glconfig.vidWidth > m_screenFrame.size.width &&
                    !Q_stricmp(m_printstring.c_str(), "@ui/quicksavecam/quicksavecam") &&
                    Cvar_VariableIntegerValue("ui_consoleHUD");
                if (inset) {
                    re.SetFull2DWindow(qtrue);
                    px = cls.glconfig.vidWidth / 6.0f;
                    py = cls.glconfig.vidHeight / 14.25f;
                }
                re.DrawStretchPic( px, py, w, h, 0, 0, 1, 1, m_print_mat->hMat );
                if (inset) re.SetFull2DWindow(qfalse);""",
        )
        patch(
            "frac = cl.snap.ps.stats[STAT_LETTERBOX]",
            'frac = !Cvar_VariableIntegerValue("cg_letterbox") ? 0 : cl.snap.ps.stats[STAT_LETTERBOX]',
        )
        # Fades and scripted letterboxes must still cover the whole world.
        for op in ("DrawBox", "AddBox", "DrawStretchPic"):
            prefix = f"re.{op}( 0, 0, "
            patch(
                prefix + "m_screenFrame.size.width",
                prefix + "cls.glconfig.vidWidth",
                1 if op == "AddBox" else 2,
            )
        patch(
            "frac * m_screenFrame.size.height, m_screenFrame.size.width,",
            "frac * m_screenFrame.size.height, cls.glconfig.vidWidth,",
        )
    if path == "renderer/tr_draw.c":
        patch(
            "Set2DWindow( 0, 0, glConfig.vidWidth, glConfig.vidHeight, 0, "
            "glConfig.vidWidth, glConfig.vidHeight, 0, -1, 1 );",
            """int w = bEnable ? glConfig.vidWidth : AliceUIWidth(glConfig.vidWidth, glConfig.vidHeight);
    Set2DWindow((glConfig.vidWidth - w) / 2, 0, w, glConfig.vidHeight,
                0, w, glConfig.vidHeight, 0, -1, 1);""",
        )
    if path == "qcommon/cl_cin.c":
        # RoQ textures can be square even when the intended display is 4:3.
        patch("*y = yscale;", "*y *= yscale;")
        patch(
            "re.DrawBox( 0, 0, w, y );\n\t\tre.DrawBox( 0, y + h, w, y );",
            """re.SetFull2DWindow(qtrue);
        re.DrawBox(0, 0, cls.glconfig.vidWidth, cls.glconfig.vidHeight);
        re.SetFull2DWindow(qfalse);""",
        )
    if path == "renderer/tr_init.c":
        # The two thumbnail writers resample from packed RGB. Leave normal
        # screenshots at full size and crop only the thumbnail source.
        width = "AliceUIWidth(glConfig.vidWidth, glConfig.vidHeight)"
        patch(
            "source = ri.Hunk_AllocateTempMemory( glConfig.vidWidth * glConfig.vidHeight * 3 );",
            f"int canvas = {width};\n"
            "\tsource = ri.Hunk_AllocateTempMemory(canvas * glConfig.vidHeight * 3);",
            2,
        )
        patch(
            "qglReadPixels( 0, 0, glConfig.vidWidth, glConfig.vidHeight, GL_RGB, GL_UNSIGNED_BYTE, source );",
            "qglReadPixels((glConfig.vidWidth - canvas) / 2, 0, canvas, glConfig.vidHeight, "
            "GL_RGB, GL_UNSIGNED_BYTE, source);",
            2,
        )
        patch("xScale = ( float )glConfig.vidWidth /", "xScale = (float)canvas /", 2)
        patch(
            "src = source + 3 * ( glConfig.vidWidth *",
            "src = source + 3 * ( canvas *",
            2,
        )
    return s
