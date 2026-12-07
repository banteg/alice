// Append a group to the active retail Settings layout. Keep its artwork,
// pointer scaling, menu focus, Apply / Cancel and Escape behavior.
namespace {
struct SettingsPane {
    typedef std::string string;
    string layout;

    void widget(const char *type, int x, int y, int width, int height,
                const string &attributes, const char *group = "group_native") {
        char rect[80];
        snprintf(rect, sizeof(rect), "rect %d %d %d %d", x, y, width, height);
        layout += string("resource ") + type + "\n{\nname Default\n" + rect +
                  "\nfgcolor 0.199 0.043 0.043 1\nbgcolor 0 0 0 0\nborderstyle NONE\n"
                  "font asrafel\ngroupid " + group + "\nfadein 0.5\n" + attributes + "\n}\n";
    }

    void button(int x, int width, const char *title, const char *action, const char *group) {
        widget("Button", x, 400, width, 35,
               string("shader ui/buttons/apply\nhovershader ui/buttons/apply_hover\n"
                      "fontjustify center center\nfontpos 37 8\ntitle \"") + title +
               "\"\nstuffcommand \"" + action + "\\n\"", group);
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
        const char *more, *apply, *cancel, *off, *sync, *prompts;
        const char *look, *deadzone, *gyro, *motion, *letterbox;
    };
    static const Labels labels[MAX_LANGUAGES] = {
        {"Advanced", "Apply", "Cancel", "Off", "Vertical sync", "Gamepad prompts",
         "Look speed", "Stick dead zone", "Gyro aiming", "Gyro speed", "Letterbox"},
        {"Erweitert", "OK", "Abbruch", "Aus", "VSync", "Gamepad-Tipps",
         "Blicktempo", "Stick-Totzone", "Gyro-Zielen", "Gyro-Tempo", "Kinobalken"},
        {"Avance", "Valider", "Annuler", "Non", "Synchro verticale", "Aide manette",
         "Vitesse de vue", "Zone morte", "Visee gyro", "Vitesse gyro", "Bandes noires"},
        {"Avanzado", "Aceptar", "Cancelar", "No", "Sinc. vertical", "Ayuda del mando",
         "Velocidad de vista", "Zona muerta", "Apuntar con giro", "Velocidad de giro", "Barras negras"},
    };
    const Labels &text = labels[language >= 0 && language < MAX_LANGUAGES ? language : 0];
    SettingsPane pane;
    using std::string;
    pane.button(103, 144, text.more, "widgetcommand TitleBar activategroup group_native", "group_main");
    pane.button(50, 110, text.apply,
                "ui_setcvars group_native; widgetcommand TitleBar activategroup group_main", "group_native");
    pane.button(184, 116, text.cancel,
                "ui_restorecvars group_native; widgetcommand TitleBar activategroup group_main", "group_native");

    const char *speed = "additem 0.25 0.25x\nadditem 0.5 0.5x\nadditem 0.75 0.75x\n"
                        "additem 1 1x\nadditem 1.25 1.25x\nadditem 1.5 1.5x\n"
                        "additem 2 2x\nadditem 3 3x\nadditem 4 4x";
    pane.list(76, "MSAA", "r_multisamples", string("additem 0 ") + text.off +
         "\nadditem 2 2x\nadditem 4 4x\nadditem 8 8x");
    pane.list(118, "Supersampling", "r_ssaa", string("additem 1 ") + text.off +
         "\nadditem 1.25 1.25x\nadditem 1.5 1.5x\nadditem 2 2x");
    pane.check(161, text.sync, "r_swapInterval");
    pane.check(192, text.prompts, "joy_prompts");
    pane.list(219, text.look, "joy_sensitivity", speed);
    pane.list(260, text.deadzone, "joy_deadzone",
         "additem 0 0\nadditem 0.05 0.05\nadditem 0.1 0.1\nadditem 0.15 0.15\n"
         "additem 0.2 0.2\nadditem 0.25 0.25\nadditem 0.3 0.3\nadditem 0.4 0.4");
    pane.check(303, text.gyro, "joy_gyro");
    pane.list(330, text.motion, "joy_gyroSensitivity", speed);
    pane.check(374, text.letterbox, "cg_letterbox");
    return pane.layout;
}
