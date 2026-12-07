// Included by cl_ui.cpp. Both startup choices use the original menu and
// cinematic machinery and are optional on profiles from either edition.
static bool title_pending;

static void UI_DrawTitleBackground() {
    Menu *menu = menuManager.FindMenu("title");
    if (!menu || !menu->isVisible()) return;
    UIReggedMaterial *mat = uWinMan.RegisterShader("title_bg.tga");
    if (!mat || !mat->hMat) return;
    // The console artwork is a single 16:9 image. Center the crop on a
    // narrower display, or leave the cleared sides visible on ultrawide.
    const float width = uii.vidHeight * (16.0f / 9.0f);
    re.SetColor(colorWhite);
    re.SetFull2DWindow(qtrue);
    re.DrawStretchPic((uii.screenWidth - width) * 0.5f, 0, width,
                      uii.vidHeight, 0, 0, 1, 1, mat->hMat);
    re.SetFull2DWindow(qfalse);
}

static void LoadStartupMenus() {
    Cvar_Get("ui_originalIntro", "0", CVAR_ARCHIVE);
    if (!Cvar_Get("ui_consoleTitle", "0", CVAR_ARCHIVE)->integer ||
        FS_ReadFileEx("ui/title.urc", NULL, qtrue) > 0 ||
        FS_ReadFileEx("title_bg.tga", NULL, qtrue) <= 0)
        return;

    const char *layout = "INT/title.urc";
    switch (g_eLanguage) {
    case LANGUAGE_GERMAN:  layout = "DEU/title.urc"; break;
    case LANGUAGE_FRENCH:  layout = "FRA/title.urc"; break;
    case LANGUAGE_SPANISH: layout = "ESN/title.urc"; break;
    default: break;
    }
    if (FS_ReadFileEx(layout, NULL, qtrue) <= 0) layout = "INT/title.urc";
    if (FS_ReadFileEx(layout, NULL, qtrue) > 0) new UILayout(layout);
}

static bool PlayStartupLogo(int stage) {
    if (!Cvar_VariableIntegerValue("ui_originalIntro")) return false;
    const char *file = stage == 4 ? "ealogo.roq" : "roguelogo.roq";
    if (FS_ReadFileEx(va("video/%s", file), NULL, qtrue) <= 0) return false;
    // The retail player interprets "2N" as "continue at intro stage N".
    // Escape ends the entire sequence. A missing logo skips just that stage.
    intro_stage.material = NULL;
    CL_PlayCinematic(file, stage == 4 ? "25" : "26");
    return true;
}

static void ShowStartupMenu() {
    bool title = title_pending && Cvar_VariableIntegerValue("ui_consoleTitle") &&
                 menuManager.FindMenu("title");
    title_pending = false;
    UI_PushMenu(title ? "title" : s_mainmenuname);
}
