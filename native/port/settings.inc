// Append two groups to the active retail Settings layout. Keep its artwork,
// pointer scaling, menu focus, Apply / Cancel and Escape behavior.
namespace {
// Retail navigation walks a dense, one-based sequence over *all* pages and
// skips disabled groups. The disc only numbers its binding list. The 2011
// PC layouts already number all the main categories and most controls.
void CompleteSettingsOrder(UIWidgetContainer *container) {
    std::vector<UIWidget *> controls;
    int last = 0;
    for (auto *item = container->getFirstChild(); item; item = item->getNextSibling()) {
        const char *kind = item->getClassname();
        if (item->m_orderNumber > last) last = item->m_orderNumber;
        if (item->m_orderNumber || !strcmp(kind, "UIButton") ||
            !strcmp(kind, "UISlider") || !strcmp(kind, "UIList") ||
            !strcmp(kind, "UICheckBox")) {
            controls.push_back(item);
        }
    }
    // The bottom edges of the four overlapping head buttons follow the
    // 2011 order. On a row of buttons, visit the leftmost one first.
    std::stable_sort(controls.begin(), controls.end(), [](UIWidget *a, UIWidget *b) {
        // A group change starts the scan after its opening button.
        if (a->m_groupId != b->m_groupId) {
            if (a->m_groupId == "group_main") return true;
            if (b->m_groupId == "group_main") return false;
            return strcmp(a->m_groupId.c_str(), b->m_groupId.c_str()) < 0;
        }
        UIRect2D r = a->getFrame(), s = b->getFrame();
        float y = r.pos.y + r.size.height, z = s.pos.y + s.size.height;
        return y == z ? r.pos.x < s.pos.x : y < z;
    });
    const bool sparse = last <= 1;
    if (sparse) last = 0;
    for (auto *item : controls) {
        if (!sparse && item->m_orderNumber) continue;
        item->m_orderNumber = ++last;
        // The illustrated disc categories and both Back buttons opt out of
        // activation in the mouse layouts. A numbered row must accept focus.
        item->AllowActivate(true);
    }
}

struct SettingsPane {
    typedef std::string string;
    string layout, group;

    void widget(const char *type, int x, int y, int width, int height,
                const string &attributes) {
        char rect[80];
        snprintf(rect, sizeof(rect), "rect %d %d %d %d", x, y, width, height);
        layout += string("resource ") + type + "\n{\nname Default\n" + rect +
                  "\nfgcolor 0.199 0.043 0.043 1\nbgcolor 0 0 0 0\nborderstyle NONE\n"
                  "font asrafel\ngroupid " + group + "\nfadein 0.5\n" + attributes + "\n}\n";
    }

    void button(int x, int width, const char *title, const string &action, int y = 400, int height = 35) {
        widget("Button", x, y, width, height,
               string("shader ui/buttons/apply\nhovershader ui/buttons/apply_hover\n"
                      "fontjustify center center\nfontpos ") + (width > 150 ? "57" : "37") + " 8\ntitle \"" + title +
               "\"\nstuffcommand \"" + action + "\\n\"");
    }
    void page(const char *name, int x, const char *title, const char *apply, const char *cancel) {
        const string back = "; widgetcommand TitleBar activategroup group_main";
        group = "group_main";
        button(x, 126, title, string("widgetcommand TitleBar activategroup ") + name);
        group = name;
        button(50, 110, apply, "ui_setcvars " + group + back);
        button(184, 116, cancel, "ui_restorecvars " + group + back);
    }

    void label(int y, const char *title) {
        widget("Label", 68, y, 220, 22,
               string("fontjustify left center\nnoinput\nallowactivate false\ntitle \"") + title + "\"");
    }
    void list(int y, const char *title, const char *cvar, const string &items) {
        label(y, title);
        widget("List", 88, y + 17, 200, 20,
               string("fontjustify center top\nlinkcvar ") + cvar + "\n" + items);
    }
    void check(int y, const char *title, const char *cvar) {
        label(y, title);
        widget("CheckBox", 260, y, 16, 16,
               string("fgcolor 1 1 1 1\nchecked_shader ui/control/checkbox_checked\n"
                      "unchecked_shader ui/control/checkbox_unchecked\nlinkcvar ") + cvar);
    }
};
}

static std::string NativeSettings(int language) {
    struct Labels {
        const char *more, *pad, *apply, *cancel, *off, *on;
        const char *fps, *smoothing, *sync, *letterbox, *hud, *logos, *title, *cursor;
        const char *prompts, *icons, *swap, *look, *invert, *deadzone, *gyro, *motion, *calibrate;
    };
    static const Labels labels[MAX_LANGUAGES] = {
        {"Advanced", "Gamepad", "Apply", "Cancel", "Off", "On",
         "Frame limit", "Camera smoothing", "Vertical sync", "Letterbox",
         "Console HUD", "Studio logos", "Console title", "Scale cursor",
         "Show prompts", "Button icons", "Swap A/B and X/Y", "Look speed",
         "Invert stick Y", "Stick dead zone", "Gyro aiming", "Gyro speed", "Calibrate gyro"},
        {"Erweitert", "Gamepad", "OK", "Abbruch", "Aus", "An",
         "FPS-Limit", "Kameraglaettung", "VSync", "Kinobalken",
         "Konsolen-HUD", "Studio-Logos", "Konsolentitel", "Zeiger skalieren",
         "Tastenhinweise", "Tastensymbole", "A/B, X/Y tauschen", "Blicktempo",
         "Stick-Y umkehren", "Stick-Totzone", "Gyro-Zielen", "Gyro-Tempo", "Gyro kalibrieren"},
        {"Avance", "Manette", "Valider", "Annuler", "Non", "Oui",
         "Limite IPS", "Lissage camera", "Synchro verticale", "Bandes noires",
         "ATH console", "Logos studios", "Titre console", "Ajuster curseur",
         "Aide manette", "Icones touches", "Inverser A/B, X/Y", "Vitesse de vue",
         "Inverser axe Y", "Zone morte", "Visee gyro", "Vitesse gyro", "Calibrer gyro"},
        {"Avanzado", "Mando", "Aceptar", "Cancelar", "No", "Si",
         "Limite de FPS", "Suavizar camara", "Sinc. vertical", "Barras negras",
         "HUD de consola", "Logos de inicio", "Titulo consola", "Escalar cursor",
         "Ayuda del mando", "Iconos de botones", "Cambiar A/B, X/Y", "Velocidad de vista",
         "Invertir eje Y", "Zona muerta", "Apuntar con giro", "Velocidad de giro", "Calibrar giro"},
    };
    const Labels &text = labels[language >= 0 && language < MAX_LANGUAGES ? language : 0];
    SettingsPane pane;
    using std::string;
    pane.page("group_native", 46, text.more, text.apply, text.cancel);
    pane.list(76, "MSAA", "r_multisamples", string("additem 0 ") + text.off +
         "\nadditem 2 2x\nadditem 4 4x\nadditem 8 8x");
    pane.list(115, "Supersampling", "r_ssaa", string("additem 1 ") + text.off +
         "\nadditem 1.25 1.25x\nadditem 1.5 1.5x\nadditem 2 2x");
    pane.list(154, text.fps, "com_maxfps", string("additem 0 ") + text.off +
         "\nadditem 30 30\nadditem 60 60\nadditem 75 75\nadditem 85 85\nadditem 90 90"
         "\nadditem 120 120\nadditem 144 144\nadditem 165 165\nadditem 240 240");
    // The client stores how much of the *new* position to use at 30 Hz.
    pane.list(193, text.smoothing, "cg_camerascale",
         "additem 0.1 0.9\nadditem 0.2 0.8\nadditem 0.315 0.685\nadditem 0.5 0.5\nadditem 1 0");
    pane.check(234, text.sync, "r_swapInterval");
    pane.check(257, text.letterbox, "cg_letterbox");
    pane.check(280, text.hud, "ui_consoleHUD");
    pane.check(303, text.logos, "ui_originalIntro");
    if (uii.ReadFile("title_bg.tga", NULL, 1) > 0)
        pane.check(326, text.title, "ui_consoleTitle");
    pane.check(349, text.cursor, "ui_scaleCursor");

    pane.page("group_gamepad", 179, text.pad, text.apply, text.cancel);
    const char *speed = "additem 0.25 0.25x\nadditem 0.5 0.5x\nadditem 0.75 0.75x\n"
                        "additem 1 1x\nadditem 1.25 1.25x\nadditem 1.5 1.5x\n"
                        "additem 2 2x\nadditem 3 3x\nadditem 4 4x";
    const string toggle = string("additem -1 Auto\nadditem 0 ") + text.off + "\nadditem 1 " + text.on;
    pane.check(73, text.prompts, "joy_prompts");
    pane.list(94, text.icons, "joy_labels",
         "additem 0 Auto\nadditem 1 Xbox\nadditem 2 Nintendo\nadditem 3 PlayStation");
    pane.list(132, text.swap, "joy_swapButtons", toggle);
    pane.list(170, text.look, "joy_sensitivity", speed);
    pane.list(208, text.invert, "joy_invertY", toggle);
    pane.list(246, text.deadzone, "joy_deadzone",
         "additem 0 0\nadditem 0.05 0.05\nadditem 0.1 0.1\nadditem 0.15 0.15\n"
         "additem 0.2 0.2\nadditem 0.25 0.25\nadditem 0.3 0.3\nadditem 0.4 0.4");
    pane.check(284, text.gyro, "joy_gyro");
    pane.list(305, text.motion, "joy_gyroSensitivity", speed);
    pane.button(78, 196, text.calibrate, "joy_calibrate", 343);
    return pane.layout;
}
