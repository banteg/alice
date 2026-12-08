// Small controller prompts inside the retail 4:3 canvas. Use the game's own
// font and SDL's physical button labels, including Nintendo's swapped A/B.
#include "q_shared.h"
#include "client.h"
#include "gamepad.h"
#include "aspect.h"

typedef struct {
    const char *select, *back, *load, *save, *assign;
} captions_t;

// The common Verdana atlas in both releases contains printable ASCII.
static const captions_t captions[MAX_LANGUAGES] = {
    [LANGUAGE_ENGLISH] = {"Select", "Back", "Quickload", "Quicksave", "Assign item"},
    [LANGUAGE_GERMAN] = {"Auswahl", "Abbruch", "Schnellladen", "Schnellspeichern", "Gegenstand zuweisen"},
    [LANGUAGE_FRENCH] = {"Valider", "Retour", "Chargement rapide", "Sauvegarde rapide", "Assigner un objet"},
    [LANGUAGE_SPANISH] = {"Elegir", "Volver", "Cargar partida", "Guardar partida", "Asignar objeto"},
};

static const char *face(SDL_Gamepad *pad, SDL_GamepadButton button, int labels) {
    bool south = button == SDL_GAMEPAD_BUTTON_SOUTH;
    switch (labels) {
    case 1: return south ? "A" : "B"; // Xbox
    case 2: return south ? "B" : "A"; // Nintendo
    case 3: return south ? "X" : "O"; // PlayStation
    }
    switch (SDL_GetGamepadButtonLabel(pad, button)) {
    case SDL_GAMEPAD_BUTTON_LABEL_A: return "A";
    case SDL_GAMEPAD_BUTTON_LABEL_B: return "B";
    case SDL_GAMEPAD_BUTTON_LABEL_CROSS: return "X";
    case SDL_GAMEPAD_BUTTON_LABEL_CIRCLE: return "O";
    default: return south ? "A" : "B";
    }
}

void DrawPadHints(SDL_Gamepad *pad, pad_hints_t mode, SDL_GamepadButton confirm, int labels) {
    const captions_t *text = &captions[g_eLanguage];
    SDL_GamepadButton back = confirm == SDL_GAMEPAD_BUTTON_SOUTH
                            ? SDL_GAMEPAD_BUTTON_EAST : SDL_GAMEPAD_BUTTON_SOUTH;
    const char *keys[] = {face(pad, confirm, labels), face(pad, back, labels)};
    const char *names[] = {text->select, text->back};
    int count = 2;
    if (mode == PAD_SAVE) {
        names[0] = text->load;
        names[1] = text->save;
    } else if (mode == PAD_ASSIGN) {
        keys[0] = "+";
        names[0] = text->assign;
        count = 1;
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
    float span = (count == 1 ? 20 : 34) * size;
    for (int i = 0; i < count; ++i)
        span += 24 * size + re.GetFontStringWidth(font, names[i]) * scale;

    float x = roundf((width - span) / 2);
    float y = height - 24 * size;
    const vec4_t ink = {0.045f, 0.032f, 0.025f, 0.88f};
    const vec4_t parchment = {1.0f, 0.92f, 0.75f, 1.0f};
    const vec4_t brass = {0.91f, 0.72f, 0.39f, 1.0f};
    re.SetFull2DWindow(qfalse);
    re.SetColor(ink);
    re.DrawBox(x, y - 14 * size, span, 28 * size);
    x += 10 * size;
    for (int i = 0; i < count; ++i) {
        re.SetColor(brass);
        re.DrawBox(x + 4 * size, y - 9 * size, 10 * size, 18 * size);
        re.DrawBox(x + 2 * size, y - 8 * size, 14 * size, 16 * size);
        re.DrawBox(x + size, y - 7 * size, 16 * size, 14 * size);
        re.DrawBox(x, y - 5 * size, 18 * size, 10 * size);
        re.SetColor(ink);
        float label = re.GetFontStringWidth(font, keys[i]) * scale;
        re.DrawString(font, keys[i], roundf(x + 9 * size - label / 2), roundf(y - 8 * size),
                      0, 0, 0, scale, scale, -1);
        x += 24 * size;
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
