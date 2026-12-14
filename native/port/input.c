#include "q_shared.h"
#include "client.h"
#include "keycodes.h"
#include "host.h"
#include "gamepad.h"
#include "aspect.h"

static double wheel_fraction;
static int wheel_steps, wheel_release;
static double motion_x, motion_y;
static bool motion_gui;
static float motion_scale;
static bool suspended;
static bool toggle_fullscreen, display_changed, return_consumed;

// The engine's setter copies the renderer's actual config to both clients.
void CL_SetFullscreen(qboolean fullscreen);
qboolean CL_SetVidMode(int mode);

static void update_display(int mode, int requested, int previous_mode) {
    if (!toggle_fullscreen && !display_changed && mode < 0 && requested < 0) return;
    int width, height;
    if (!SDL_GetWindowSizeInPixels(window, &width, &height) || width < 1 || height < 1) return;
    bool fullscreen = (SDL_GetWindowFlags(window) & SDL_WINDOW_FULLSCREEN) != 0;
    glconfig_t *config = &cls.glconfig;
    display_changed = false;
    if (requested >= 0 && !hidden) fullscreen = requested != 0;
    if (!toggle_fullscreen && mode < 0 && config->vidWidth == width && config->vidHeight == height &&
        config->isFullscreen == fullscreen) return;
    if (toggle_fullscreen) fullscreen = !fullscreen;
    toggle_fullscreen = false;

    int x, y, old_height = config->vidHeight;
    int old_width = AliceUIWidth(config->vidWidth, old_height);
    CL_GetMouseState(&x, &y, NULL);
    if (mode >= 0 && config->isFullscreen && !fullscreen) CL_SetFullscreen(qfalse);
    if (mode >= 0 && !CL_SetVidMode(mode)) {
        Com_Printf("Cannot set window size: %s\n", SDL_GetError());
        Cvar_SetValue("r_mode", previous_mode);
    }
    // Also refresh the renderer and cgame after a native resize.
    CL_SetFullscreen(fullscreen);
    if (!hidden) Cvar_Set("r_fullscreen", config->isFullscreen ? "1" : "0");
    int canvas = AliceUIWidth(config->vidWidth, config->vidHeight);
    if (old_width > 0 && old_height > 0) {
        x = (int)lround((double)x * canvas / old_width);
        y = (int)lround((double)y * config->vidHeight / old_height);
        CL_SetMousePos(x, y);
    }
    UI_ResolutionChange();
    printf("DISPLAY changed fullscreen=%d size=%dx%d cursor=%d,%d\n",
           config->isFullscreen, config->vidWidth, config->vidHeight, x, y);
}

// The retail menu latches these values so Cancel can discard them. On Apply
// commit only the two display cvars before checking for a renderer restart.
void ApplyMenuDisplay(void) {
    cvar_t *mode = Cvar_FindVar("r_mode");
    cvar_t *full = Cvar_FindVar("r_fullscreen");
    int old = mode ? mode->integer : 0;
    int requested = -1, index = -1;
    if (mode && mode->latchedString) {
        index = Cvar_Get("r_mode", "", 0)->integer;
        if (index < 0 || index >= g_NumValidRes) {
            Cvar_SetValue("r_mode", old);
            index = -1;
        } else if (index == old) index = -1;
    }
    if (full && full->latchedString)
        requested = Cvar_Get("r_fullscreen", "", 0)->integer != 0;
#ifdef __EMSCRIPTEN__
    if (index >= 0 && CL_SetVidMode(index)) UI_ResolutionChange();
    if (requested >= 0) Cvar_Set("r_fullscreen", "0");
#else
    if (window && (index >= 0 || requested >= 0)) update_display(index, requested, old);
#endif
}

// The retail checkbox queues "set m_pitch ±0.022" immediately, but the
// Settings snapshot only covers its boolean. Commit just the sign on Apply
// so a custom magnitude (including a very small one) survives the round trip.
void ApplyMenuPitch(void) {
    bool inverted = m_invert_pitch->integer != 0;
    if (!m_pitch->value || inverted == (m_pitch->value < 0)) return;
    const char *amount = m_pitch->string;
    while (isspace((unsigned char)*amount)) ++amount;
    if (*amount == '-' || *amount == '+') ++amount;
    Cvar_Set("m_pitch", va("%s%s", inverted ? "-" : "", amount));
}

static int Key(SDL_KeyboardEvent *key) {
    if (key->key >= 32 && key->key <= 126) return tolower(key->key);
    if (key->key >= SDLK_F1 && key->key <= SDLK_F12) return K_F1 + (key->key - SDLK_F1);
    switch (key->key) {
    case SDLK_RETURN: return K_ENTER;
    case SDLK_KP_ENTER: return K_KP_ENTER;
    case SDLK_ESCAPE: return K_ESCAPE;
    case SDLK_BACKSPACE: return K_BACKSPACE;
    case SDLK_TAB: return K_TAB;
    case SDLK_PAUSE: return K_PAUSE;
    case SDLK_CAPSLOCK: return K_CAPSLOCK;
    case SDLK_UP: return K_UPARROW;
    case SDLK_DOWN: return K_DOWNARROW;
    case SDLK_LEFT: return K_LEFTARROW;
    case SDLK_RIGHT: return K_RIGHTARROW;
    case SDLK_LSHIFT: case SDLK_RSHIFT: return K_SHIFT;
    case SDLK_LCTRL: case SDLK_RCTRL: return K_CTRL;
    case SDLK_LALT: case SDLK_RALT: return K_ALT;
    case SDLK_LGUI: case SDLK_RGUI: return K_COMMAND;
    case SDLK_PAGEUP: return K_PGUP;
    case SDLK_PAGEDOWN: return K_PGDN;
    case SDLK_DELETE: return K_DEL;
    case SDLK_INSERT: return K_INS;
    case SDLK_HOME: return K_HOME;
    case SDLK_END: return K_END;
    default: return 0;
    }
}

static int Mouse(int b) {
    switch (b) {
    case SDL_BUTTON_LEFT: return K_MOUSE1;
    case SDL_BUTTON_RIGHT: return K_MOUSE2;
    case SDL_BUTTON_MIDDLE: return K_MOUSE3;
    case SDL_BUTTON_X1: return K_MOUSE4;
    case SDL_BUTTON_X2: return K_MOUSE5;
    default: return 0;
    }
}

// SDL can deliver subpixel deltas. Quantize only when crossing the integer
// engine boundary, keeping each signed remainder for the next event.
static int whole_delta(double *remainder, double delta) {
    if (!isfinite(delta)) return 0;
    double value = *remainder + SDL_clamp(delta, -65536.0, 65536.0);
    double nearest = round(value);
    if (fabs(value - nearest) < 1e-6) value = nearest;
    int steps = (int)value;
    *remainder = value - steps;
    return steps;
}

void InputFrame(void) {
    if (window && !hidden) update_display(-1, -1, 0);
    if (motion_gui != !!in_guimouse) motion_x = motion_y = 0;
    // Workers have no SDL window. Their focus comes from the page's events.
    bool focus = !window || (SDL_GetWindowFlags(window) & SDL_WINDOW_INPUT_FOCUS);
    // A scripted pad follows recorded focus changes, including across a
    // desktop Space switch. Live play still requires actual window focus.
    PadFrame(!suspended && (focus || hidden || ReplayActive()));
    if (hidden || !window || ReplayActive()) return;
    if (focus != SDL_GetWindowRelativeMouseMode(window))
        SDL_SetWindowRelativeMouseMode(window, focus);
}

static sysEvent_t Event(sysEventType_t kind, int a, int b) {
    return (sysEvent_t){Sys_Milliseconds(), kind, a, b, 0, NULL};
}

// SDL coalesces wheel notches and sends fractional steps from trackpads.
// A change in direction starts a fresh notch. Drain each press and release
// before fetching the next SDL event, preserving order with other controls.
static void scroll(const SDL_MouseWheelEvent *event) {
    double amount = event->direction == SDL_MOUSEWHEEL_FLIPPED ? -event->y : event->y;
    if (!isfinite(amount) || !amount) return;
    if (amount * wheel_fraction < 0) wheel_fraction = 0;
    wheel_steps = whole_delta(&wheel_fraction, SDL_clamp(amount, -256.0, 256.0));
}

sysEvent_t Sys_GetEvent(void) {
    SDL_Event e;
    static char text[MAX_STRING_CHARS];
    static const char *next = text;
    for (;;) {
        if (wheel_release) {
            int key = wheel_release;
            wheel_release = 0;
            return Event(SE_KEY, key, 0);
        }
        if (wheel_steps) {
            wheel_release = wheel_steps > 0 ? K_MWHEELUP : K_MWHEELDOWN;
            wheel_steps += wheel_steps > 0 ? -1 : 1;
            return Event(SE_KEY, wheel_release, 1);
        }
        // SDL may commit several characters at once. The retail console
        // and text controls accept printable ASCII, one SE_CHAR per call.
        while (*next) {
            int c = (unsigned char)*next++;
            if (c >= 32 && c < 127) return Event(SE_CHAR, c, 0);
        }
        if (!SDL_PollEvent(&e)) break;
        // Scripted events have no window ID. Keep live mouse motion (including
        // Cocoa cursor warps during a Space switch) out of a fixed input run.
        // Continue processing real window changes and close requests.
        if (ReplayActive()) {
            switch (e.type) {
            case SDL_EVENT_KEY_DOWN: case SDL_EVENT_KEY_UP:
                if (e.key.windowID) continue;
                break;
            case SDL_EVENT_MOUSE_MOTION:
                if (e.motion.windowID) continue;
                break;
            case SDL_EVENT_MOUSE_BUTTON_DOWN: case SDL_EVENT_MOUSE_BUTTON_UP:
                if (e.button.windowID) continue;
                break;
            case SDL_EVENT_MOUSE_WHEEL:
                if (e.wheel.windowID) continue;
                break;
            case SDL_EVENT_TEXT_INPUT:
                if (e.text.windowID) continue;
                break;
            case SDL_EVENT_WINDOW_FOCUS_LOST: case SDL_EVENT_WINDOW_FOCUS_GAINED:
                if (e.window.windowID) continue;
                break;
            }
        }
        if (suspended && (e.type == SDL_EVENT_KEY_DOWN || e.type == SDL_EVENT_KEY_UP ||
            e.type == SDL_EVENT_TEXT_INPUT || e.type == SDL_EVENT_MOUSE_MOTION ||
            e.type == SDL_EVENT_MOUSE_BUTTON_DOWN || e.type == SDL_EVENT_MOUSE_BUTTON_UP ||
            e.type == SDL_EVENT_MOUSE_WHEEL)) continue;
        PadEvent(&e);
        int code;
        switch (e.type) {
        case SDL_EVENT_QUIT:
        case SDL_EVENT_WINDOW_CLOSE_REQUESTED:
            Cbuf_AddText("quit\n");
            break;
        case SDL_EVENT_WINDOW_FOCUS_LOST:
            suspended = true;
            wheel_fraction = 0;
            motion_x = motion_y = 0;
            return_consumed = false;
            Key_ClearStates();
            break;
        case SDL_EVENT_WINDOW_FOCUS_GAINED:
            suspended = false;
            break;
        case SDL_EVENT_WINDOW_ENTER_FULLSCREEN: case SDL_EVENT_WINDOW_LEAVE_FULLSCREEN:
        case SDL_EVENT_WINDOW_PIXEL_SIZE_CHANGED:
            if (window && e.window.windowID == SDL_GetWindowID(window)) display_changed = true;
            break;
        case SDL_EVENT_KEY_DOWN: case SDL_EVENT_KEY_UP:
            if (e.key.key == SDLK_F11 ||
                (e.key.key == SDLK_RETURN && (return_consumed || (e.key.mod & (SDL_KMOD_ALT | SDL_KMOD_GUI))))) {
                if (e.key.key == SDLK_RETURN) return_consumed = e.key.down;
                if (e.key.down && !e.key.repeat && !hidden) toggle_fullscreen = !toggle_fullscreen;
                break;
            }
            code = Key(&e.key);
            if (code) return Event(SE_KEY, code, e.key.down);
            break;
        case SDL_EVENT_TEXT_INPUT:
            SDL_strlcpy(text, e.text.text, sizeof(text));
            next = text;
            break;
        case SDL_EVENT_MOUSE_MOTION: {
            // Menus consume drawable pixels. Camera sensitivity is independent
            // of pixel density, and the gamepad cursor already uses vidHeight.
            float scale = in_guimouse && window ? SDL_GetWindowPixelDensity(window) : 1.0f;
            if (motion_gui != !!in_guimouse || motion_scale != scale) {
                motion_gui = !!in_guimouse;
                motion_scale = scale;
                motion_x = motion_y = 0;
            }
            int dx = whole_delta(&motion_x, e.motion.xrel * scale);
            int dy = whole_delta(&motion_y, e.motion.yrel * scale);
            if (dx || dy) return Event(SE_MOUSE, dx, dy);
            break;
        }
        case SDL_EVENT_MOUSE_BUTTON_DOWN: case SDL_EVENT_MOUSE_BUTTON_UP:
            code = Mouse(e.button.button);
            if (code) return Event(SE_KEY, code, e.button.down);
            break;
        case SDL_EVENT_MOUSE_WHEEL:
            scroll(&e.wheel);
            break;
        }
    }
    return Event(SE_NONE, 0, 0);
}
