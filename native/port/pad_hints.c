// Small controller prompts inside the retail 4:3 canvas. Use the game's own
// font and SDL's physical button labels, including Nintendo's swapped A/B.
#include "q_shared.h"
#include "client.h"
#include "gamepad.h"
#include "aspect.h"

typedef struct {
    const char *select, *back, *load, *save, *assign;
    const char *open, *write, *page, *bind, *clear, *cancel;
} captions_t;

// The common Verdana atlas in both releases contains printable ASCII.
static const captions_t captions[MAX_LANGUAGES] = {
    [LANGUAGE_ENGLISH] = {"Select", "Back", "Quickload", "Quicksave", "Assign item",
                         "Load", "Save", "Page", "Assign", "Clear", "Cancel"},
    [LANGUAGE_GERMAN] = {"Auswahl", "Abbruch", "Schnellladen", "Schnellspeichern", "Gegenstand zuweisen",
                        "Laden", "Speichern", "Seite", "Belegen", "Loeschen", "Abbruch"},
    [LANGUAGE_FRENCH] = {"Valider", "Retour", "Chargement rapide", "Sauvegarde rapide", "Assigner un objet",
                        "Charger", "Sauver", "Page", "Assigner", "Effacer", "Annuler"},
    [LANGUAGE_SPANISH] = {"Elegir", "Volver", "Cargar partida", "Guardar partida", "Asignar objeto",
                         "Cargar", "Guardar", "Pagina", "Asignar", "Borrar", "Cancelar"},
};

typedef struct {
    const char *face[4], *pair, *lb, *rb, *lt, *rt, *back, *start;
} buttons_t;

static const buttons_t *buttons(SDL_Gamepad *pad, int labels) {
    // SDL reports the face buttons in south, east, west, north order.
    static const buttons_t xbox = {{"A", "B", "X", "Y"}, "LB/RB", "LB", "RB", "LT", "RT", "View", "Start"};
    static const buttons_t nintendo = {{"B", "A", "Y", "X"}, "L/R", "L", "R", "ZL", "ZR", "-", "+"};
    static const buttons_t playstation = {{"X", "O", "Sq", "Tri"}, "L1/R1", "L1", "R1", "L2", "R2", "Share", "Options"};
    if (labels == 1) return &xbox;
    if (labels == 2) return &nintendo;
    if (labels == 3) return &playstation;
    if (!pad) return &xbox;
    switch (SDL_GetGamepadButtonLabel(pad, SDL_GAMEPAD_BUTTON_SOUTH)) {
    case SDL_GAMEPAD_BUTTON_LABEL_B: return &nintendo;
    case SDL_GAMEPAD_BUTTON_LABEL_CROSS: return &playstation;
    default: return &xbox;
    }
}

const char *PadButtonName(SDL_Gamepad *pad, int labels, int physical) {
    const buttons_t *set = buttons(pad, labels);
    if (physical >= SDL_GAMEPAD_BUTTON_SOUTH && physical <= SDL_GAMEPAD_BUTTON_NORTH)
        return set->face[physical];
    switch (physical) {
    case SDL_GAMEPAD_BUTTON_LEFT_SHOULDER: return set->lb;
    case SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER: return set->rb;
    case PAD_LT: return set->lt;
    case PAD_RT: return set->rt;
    case SDL_GAMEPAD_BUTTON_LEFT_STICK: return "L3";
    case SDL_GAMEPAD_BUTTON_RIGHT_STICK: return "R3";
    case SDL_GAMEPAD_BUTTON_DPAD_UP: return "D-Up";
    case SDL_GAMEPAD_BUTTON_DPAD_RIGHT: return "D-R";
    case SDL_GAMEPAD_BUTTON_DPAD_DOWN: return "D-Dn";
    case SDL_GAMEPAD_BUTTON_DPAD_LEFT: return "D-L";
    case SDL_GAMEPAD_BUTTON_BACK: return set->back;
    case SDL_GAMEPAD_BUTTON_START: return set->start;
    default: return "";
    }
}

void DrawPadHints(SDL_Gamepad *pad, pad_hints_t mode, SDL_GamepadButton confirm, int labels) {
    const captions_t *text = &captions[g_eLanguage];
    SDL_GamepadButton back = confirm == SDL_GAMEPAD_BUTTON_SOUTH
                            ? SDL_GAMEPAD_BUTTON_EAST : SDL_GAMEPAD_BUTTON_SOUTH;
    const buttons_t *set = buttons(pad, labels);
    const char *const *button = set->face;
    const char *keys[4] = {button[confirm], button[back]};
    const char *names[4] = {text->select, text->back};
    int count = 2;
    if (mode == PAD_WAIT) {
        keys[0] = set->start;
        names[0] = text->cancel;
        count = 1;
    } else if (mode == PAD_BIND) {
        names[0] = text->bind;
        keys[count] = button[confirm == SDL_GAMEPAD_BUTTON_SOUTH
                             ? SDL_GAMEPAD_BUTTON_WEST : SDL_GAMEPAD_BUTTON_NORTH];
        names[count++] = text->clear;
    } else if (mode == PAD_SAVE) {
        names[0] = text->load;
        names[1] = text->save;
    } else if (mode == PAD_ASSIGN) {
        keys[0] = "+";
        names[0] = text->assign;
        count = 1;
    } else if (mode == PAD_GRID || mode == PAD_BROWSE) {
        names[0] = text->open;
        if (mode == PAD_GRID) {
            keys[count] = button[confirm == SDL_GAMEPAD_BUTTON_SOUTH
                                 ? SDL_GAMEPAD_BUTTON_WEST : SDL_GAMEPAD_BUTTON_NORTH];
            names[count++] = text->write;
        }
        keys[count] = set->pair;
        names[count++] = text->page;
    }

    // R_LoadFont caches by name, and the cache is reset at renderer restart.
    fontheader_t *font = re.LoadFont("verdana-12");
    if (!font) return;
    int height = cls.glconfig.vidHeight;
    int width = AliceUIWidth(cls.glconfig.vidWidth, height);
    float size = fminf(width / 640.0f, height / 480.0f);
    float line = re.GetFontHeight(font);
    if (size <= 0 || line <= 0) return;
    float scale = 16 * size / line;
    float span = (20 + (count - 1) * 14) * size;
    float key_width[4];
    for (int i = 0; i < count; ++i) {
        float label = re.GetFontStringWidth(font, keys[i]) * scale;
        key_width[i] = fmaxf(18 * size, label + 6 * size);
        span += key_width[i] + 6 * size + re.GetFontStringWidth(font, names[i]) * scale;
    }

    float x = roundf((width - span) / 2);
    // Leave the page arrows just above the strip on the projector screen.
    float y = height - ((mode == PAD_BROWSE || mode == PAD_GRID) ? 16 : 24) * size;
    const vec4_t ink = {0.045f, 0.032f, 0.025f, 0.88f};
    const vec4_t parchment = {1.0f, 0.92f, 0.75f, 1.0f};
    const vec4_t brass = {0.91f, 0.72f, 0.39f, 1.0f};
    re.SetFull2DWindow(qfalse);
    re.SetColor(ink);
    re.DrawBox(x, y - 14 * size, span, 28 * size);
    x += 10 * size;
    for (int i = 0; i < count; ++i) {
        re.SetColor(brass);
        float w = key_width[i];
        re.DrawBox(x + 4 * size, y - 9 * size, w - 8 * size, 18 * size);
        re.DrawBox(x + 2 * size, y - 8 * size, w - 4 * size, 16 * size);
        re.DrawBox(x + size, y - 7 * size, w - 2 * size, 14 * size);
        re.DrawBox(x, y - 5 * size, w, 10 * size);
        re.SetColor(ink);
        float label = re.GetFontStringWidth(font, keys[i]) * scale;
        re.DrawString(font, keys[i], roundf(x + (w - label) / 2), roundf(y - 8 * size),
                      0, 0, 0, scale, scale, -1);
        x += w + 6 * size;
        re.SetColor(parchment);
        re.DrawString(font, names[i], roundf(x), roundf(y - 8 * size), 0, 0, 0, scale, scale, -1);
        x += re.GetFontStringWidth(font, names[i]) * scale + 14 * size;
    }
    re.SetColor(colorWhite);
}

// Calibration is an explicit action. Show the result even if prompts are off
// or the user opened Settings with the mouse and no controller is attached.
void DrawGyroStatus(gyro_status_t status) {
    static const char *messages[MAX_LANGUAGES][GYRO_CLEARED + 1] = {
        [LANGUAGE_ENGLISH] = {NULL, "Place the controller on a still surface", "Gyro calibrated",
            "Controller moved. Try again.", "No gyroscope available", "Calibration interrupted", "Calibration cleared"},
        [LANGUAGE_GERMAN] = {NULL, "Gamepad ruhig ablegen", "Gyro kalibriert",
            "Gamepad bewegt. Erneut versuchen.", "Kein Gyro gefunden", "Kalibrierung abgebrochen", "Kalibrierung entfernt"},
        [LANGUAGE_FRENCH] = {NULL, "Poser la manette sans la bouger", "Gyroscope calibre",
            "Manette en mouvement. Reessayer.", "Aucun gyroscope", "Calibrage interrompu", "Calibrage efface"},
        [LANGUAGE_SPANISH] = {NULL, "Deja el mando en una superficie estable", "Giroscopio calibrado",
            "El mando se ha movido. Reintenta.", "Giroscopio no disponible", "Calibracion interrumpida", "Calibracion borrada"},
    };
    const char *message = messages[g_eLanguage][status];
    fontheader_t *font = re.LoadFont("verdana-12");
    if (!font || !message) return;
    int height = cls.glconfig.vidHeight;
    int width = AliceUIWidth(cls.glconfig.vidWidth, height);
    float size = fminf(width / 640.0f, height / 480.0f);
    float line = re.GetFontHeight(font);
    if (size <= 0 || line <= 0) return;
    float scale = 16 * size / line;
    float span = re.GetFontStringWidth(font, message) * scale + 20 * size;
    float x = roundf((width - span) / 2), y = height - 24 * size;
    const vec4_t ink = {0.045f, 0.032f, 0.025f, 0.88f};
    const vec4_t parchment = {1.0f, 0.92f, 0.75f, 1.0f};
    re.SetFull2DWindow(qfalse);
    re.SetColor(ink);
    re.DrawBox(x, y - 14 * size, span, 28 * size);
    re.SetColor(parchment);
    re.DrawString(font, message, roundf(x + 10 * size), roundf(y - 8 * size),
                  0, 0, 0, scale, scale, -1);
    re.SetColor(colorWhite);
}
