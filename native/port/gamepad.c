// Translate SDL's positional gamepad layout at the original JOY/axis boundary.
// Use button events for short taps, but sample held axes on every frame:
// a level change clears cl.joystickAxis even if the sticks haven't moved.
#include "q_shared.h"
#include "client.h"
#include "bg_public.h"
#include "keys.h"
#include "keycodes.h"
#include "host.h"
#include "gamepad.h"

static SDL_Gamepad *pad;
static SDL_JoystickID device;
static bool initialized, focused, menu, navigating, last_pad;
static int held[SDL_GAMEPAD_BUTTON_COUNT + 2];
static cvar_t *enabled, *deadzone, *look, *prompts;
static cvar_t *swap_faces, *labels;
static float cursor_x, cursor_y;
static int last_time;

static const int buttons[] = {
    [SDL_GAMEPAD_BUTTON_SOUTH] = K_JOY15, [SDL_GAMEPAD_BUTTON_EAST] = K_JOY14,
    [SDL_GAMEPAD_BUTTON_WEST] = K_JOY16, [SDL_GAMEPAD_BUTTON_NORTH] = K_JOY13,
    [SDL_GAMEPAD_BUTTON_BACK] = K_JOY1, [SDL_GAMEPAD_BUTTON_START] = K_ESCAPE,
    [SDL_GAMEPAD_BUTTON_LEFT_STICK] = K_JOY2, [SDL_GAMEPAD_BUTTON_RIGHT_STICK] = K_JOY3,
    [SDL_GAMEPAD_BUTTON_LEFT_SHOULDER] = K_JOY11, [SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER] = K_JOY12,
    [SDL_GAMEPAD_BUTTON_DPAD_UP] = K_JOY5, [SDL_GAMEPAD_BUTTON_DPAD_RIGHT] = K_JOY6,
    [SDL_GAMEPAD_BUTTON_DPAD_DOWN] = K_JOY7, [SDL_GAMEPAD_BUTTON_DPAD_LEFT] = K_JOY8,
    [PAD_LT] = K_JOY9, [PAD_RT] = K_JOY10,
};

static void defaults(void) {
    // The disc doesn't ship JOY bindings. Install missing defaults only on
    // first use, then respect unbinds and remaps in the player's own profile.
    cvar_t *installed = Cvar_Get("joy_defaults", "0", CVAR_ARCHIVE);
    if (installed->integer) return;
    const char *bindings[] = {
        "cheshire", NULL, "centerview", NULL, "use knife", "use cards", "use mallet",
        "use icewand", "+attackleft", "+attackright", "prevweapon", "nextweapon",
        "+attackleft", "+UseAndDown", "+moveup", "+attackright"
    };
    for (int i = 0; i < SDL_arraysize(bindings); ++i) {
        const char *old = Key_GetBinding(K_JOY1 + i);
        if (!bindings[i] || (old && *old)) continue;
        if (K_JOY1 + i == K_JOY14)
            Cbuf_AddText("alias +UseAndDown \"+use; +movedown\"\nalias -UseAndDown \"-use; -movedown\"\n");
        Key_SetBinding(K_JOY1 + i, bindings[i]);
    }
    Cvar_Set("joy_defaults", "1");
}

static void bind_item(int key) {
    int index = cl.snap.ps.activeItems[ITEM_NAME_WEAPON_RIGHT];
    if (!cl.snap.valid || index <= 0 || index >= MAX_ITEMS) return;
    const char *name = CL_ConfigString(CS_ITEMS + index);
    if (!name || !*name || strlen(name) >= MAX_QPATH) return;
    for (const char *p = name; *p; ++p)
        if (!isalnum((unsigned char)*p) && *p != '_') return;
    Key_SetBinding(key, va("use %s", name));
    Com_Printf("Gamepad: %s selects %s\n", Key_KeynumToString(key), name);
}

// Swapping twice restores the original position. The hints use this same
// mapping in reverse to find the printed label for each logical action.
static int layout(int b) {
    if (b < SDL_GAMEPAD_BUTTON_SOUTH || b > SDL_GAMEPAD_BUTTON_NORTH) return b;
    // Ask the device, independently of any override for the on-screen icons.
    // Automatic mode keeps A as confirm on a Switch Pro or paired Joy-Cons.
    if (swap_faces->integer < 0) {
        if (!pad || SDL_GetGamepadButtonLabel(pad, SDL_GAMEPAD_BUTTON_SOUTH) != SDL_GAMEPAD_BUTTON_LABEL_B ||
            SDL_GetGamepadButtonLabel(pad, SDL_GAMEPAD_BUTTON_EAST) != SDL_GAMEPAD_BUTTON_LABEL_A)
            return b;
    } else if (!swap_faces->integer) return b;
    switch (b) {
    case SDL_GAMEPAD_BUTTON_SOUTH: return SDL_GAMEPAD_BUTTON_EAST;
    case SDL_GAMEPAD_BUTTON_EAST: return SDL_GAMEPAD_BUTTON_SOUTH;
    case SDL_GAMEPAD_BUTTON_WEST: return SDL_GAMEPAD_BUTTON_NORTH;
    case SDL_GAMEPAD_BUTTON_NORTH: return SDL_GAMEPAD_BUTTON_WEST;
    default: return b;
    }
}

// The Controls list has one narrow column. Show the first two assigned
// buttons and a + for further assignments. Clear removes the leftmost one.
static int next_binding(const char *command, int after) {
    for (int i = after + 1; i < SDL_arraysize(buttons); ++i) {
        if (buttons[i] < K_JOY1 || buttons[i] > K_JOY32) continue;
        const char *value = Key_GetBinding(buttons[i]);
        if (!value || !*value) continue;
        if (!Q_stricmp(command, value)) return i;
        if (!Q_stricmp(value, "+UseAndDown") &&
            (!Q_stricmp(command, "+use") || !Q_stricmp(command, "+movedown"))) return i;
    }
    return -1;
}

static const char *button_name(int logical) {
    return PadButtonName(pad, labels->integer, layout(logical));
}

// The illustration has fixed physical callouts. Look up the logical JOY
// key currently emitted at that position, including face-button swaps.
static int diagram_button(int key) {
    for (int i = 0; i < SDL_arraysize(buttons); ++i) {
        if (buttons[i] == key) return i;
    }
    return -1;
}

const char *PadDiagramCommand(int key) {
    int b = diagram_button(key);
    return b < 0 ? NULL : Key_GetBinding(buttons[layout(b)]);
}

const char *PadDiagramGlyph(int key) {
    // Leave the original Xbox artwork intact when it matches the device.
    if (!strcmp(PadButtonName(pad, labels->integer, SDL_GAMEPAD_BUTTON_SOUTH), "A"))
        return NULL;
    int b = diagram_button(key);
    return b < 0 ? NULL : PadButtonName(pad, labels->integer, b);
}

const char *PadBindingLabel(const char *command) {
    if (!pad || !last_pad) return NULL;
    int a = next_binding(command, -1);
    if (a != -1) {
        int b = next_binding(command, a);
        if (b == -1) return button_name(a);
        return va("%s/%s%s", button_name(a), button_name(b),
                  next_binding(command, b) == -1 ? "" : "+");
    }
    // Always available, independently of the editable JOY bindings.
    if (!Q_stricmp(command, "+forward") || !Q_stricmp(command, "+back") ||
        !Q_stricmp(command, "+moveleft") || !Q_stricmp(command, "+moveright")) return "LS";
    if (!Q_stricmp(command, "+left") || !Q_stricmp(command, "+right")) return "RS";
    if (!Q_stricmp(command, "pause")) return button_name(SDL_GAMEPAD_BUTTON_START);
    if (!Q_stricmp(command, "loadgame quicksave"))
        return va("R3+%s", button_name(SDL_GAMEPAD_BUTTON_SOUTH));
    if (!Q_stricmp(command, "savegame quicksave"))
        return va("R3+%s", button_name(SDL_GAMEPAD_BUTTON_EAST));
    return "--";
}

bool PadClearBinding(const char *command) {
    if (!pad || !last_pad) return false;
    int b = next_binding(command, -1);
    if (b == -1) return true;
    int key = buttons[b];
    // The stock B binding appears on two different rows. Leave the other
    // action available when removing one of them.
    const char *replacement = "";
    if (!Q_stricmp(Key_GetBinding(key), "+UseAndDown"))
        replacement = !Q_stricmp(command, "+use") ? "+movedown" : "+use";
    Key_SetBinding(key, replacement);
    return true;
}

static bool can_save(void) {
    extern int sv_saveDisabled;
    return cls.state == CA_ACTIVE && cl.snap.valid && cl.snap.ps.stats[STAT_HEALTH] > 0 &&
           !sv_saveDisabled;
}

static void button(int b, bool down) {
    if (b < 0 || b >= SDL_arraysize(buttons)) return;
    if (!down) {
        // Always release the key chosen on press, even across menu changes.
        int key = held[b];
        held[b] = 0;
        if (key && keys[key].down) CL_KeyEvent(key, qfalse, Sys_Milliseconds());
        return;
    }
    int logical = layout(b);
    int key = buttons[logical];
    if (!focused || !key || held[b]) return;
    last_pad = true;
    if (menu && !UI_BindActive()) {
        switch (logical) {
        case SDL_GAMEPAD_BUTTON_DPAD_UP:    key = K_UPARROW; break;
        case SDL_GAMEPAD_BUTTON_DPAD_RIGHT: key = K_RIGHTARROW; break;
        case SDL_GAMEPAD_BUTTON_DPAD_DOWN:  key = K_DOWNARROW; break;
        case SDL_GAMEPAD_BUTTON_DPAD_LEFT:  key = K_LEFTARROW; break;
        case SDL_GAMEPAD_BUTTON_SOUTH: key = navigating || !in_guimouse ? K_ENTER : K_MOUSE1; break;
        case SDL_GAMEPAD_BUTTON_EAST:
        case SDL_GAMEPAD_BUTTON_START: key = K_ESCAPE; break;
        // Only the focused save list should receive its retail JOY shortcuts.
        // In Settings JOY16 would immediately apply the current page.
        case SDL_GAMEPAD_BUTTON_WEST:
            if (navigating && UI_BindListActive()) {
                key = K_BACKSPACE;
                break;
            }
            if (!can_save() || !UI_SaveGridActive()) return;
            break;
        case SDL_GAMEPAD_BUTTON_LEFT_SHOULDER:
        case SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER:
            if (!UI_SaveGridActive()) return;
            navigating = true;
            break;
        default: return;
        }
        if (key >= K_UPARROW && key <= K_RIGHTARROW) navigating = true;
    } else if (!menu && cls.state == CA_ACTIVE) {
        if (key >= K_JOY5 && key <= K_JOY8 && held[SDL_GAMEPAD_BUTTON_LEFT_STICK]) {
            bind_item(key);
            return;
        }
        if (held[SDL_GAMEPAD_BUTTON_RIGHT_STICK] && (key == K_JOY15 || key == K_JOY14)) {
            Cbuf_AddText(key == K_JOY15 ? "loadgame quicksave\n" : "savegame quicksave\n");
            return;
        }
    }
    if (keys[key].down) return;
    held[b] = key;
    CL_KeyEvent(key, qtrue, Sys_Milliseconds());
}

static void reset(void) {
    for (int i = 0; i < SDL_arraysize(held); ++i) button(i, false);
    for (int i = AXIS_SIDE; i <= AXIS_ROLL; ++i) CL_JoystickEvent(i, 0, 0);
    cursor_x = cursor_y = 0;
    navigating = false;
    last_time = 0;
}

static void connect_pad(SDL_JoystickID id) {
    if (pad || !enabled->integer) return;
    // Automated runs must be isolated from any physical devices on this Mac.
    if ((hidden || ReplayActive()) && !SDL_IsJoystickVirtual(id)) return;
    pad = SDL_OpenGamepad(id);
    if (!pad) return;
    device = id;
    GyroConnect(pad, id);
    last_pad = false;
    defaults();
    Com_Printf("Gamepad connected: %s\n", SDL_GetGamepadName(pad));
}

static void discover(void) {
    int count = 0;
    SDL_JoystickID *ids = SDL_GetGamepads(&count);
    for (int i = 0; !pad && i < count; ++i) connect_pad(ids[i]);
    SDL_free(ids);
}

void PadRegisterSettings(void) {
    enabled = Cvar_Get("in_gamepad", "1", CVAR_ARCHIVE);
    prompts = Cvar_Get("joy_prompts", "1", CVAR_ARCHIVE);
    swap_faces = Cvar_Get("joy_swapButtons", "-1", CVAR_ARCHIVE);
    labels = Cvar_Get("joy_labels", "0", CVAR_ARCHIVE);
    deadzone = Cvar_Get("joy_deadzone", "0.2", CVAR_ARCHIVE);
    look = Cvar_Get("joy_sensitivity", "1", CVAR_ARCHIVE);
    Cvar_Get("joy_invertY", "-1", CVAR_ARCHIVE);
    GyroRegister();
}

void PadInit(void) {
    if (initialized) return;
    if (!window || hidden || ReplayActive()) SDL_SetHint(SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS, "1");
    if (!SDL_InitSubSystem(SDL_INIT_GAMEPAD)) {
        Com_Printf("Gamepad input unavailable: %s\n", SDL_GetError());
        return;
    }
    initialized = true;
    discover();
}

static void disconnect(void) {
    if (!pad) return;
    reset();
    GyroDisconnect();
    SDL_CloseGamepad(pad);
    pad = NULL;
    device = 0;
    Com_Printf("Gamepad disconnected\n");
}

void PadShutdown(void) {
    GyroDisconnect();
    if (pad) SDL_CloseGamepad(pad);
    pad = NULL;
    VirtualPadShutdown();
    if (initialized) SDL_QuitSubSystem(SDL_INIT_GAMEPAD);
    initialized = false;
}

void PadEvent(const SDL_Event *event) {
    if (!initialized) return;
    switch (event->type) {
    case SDL_EVENT_GAMEPAD_ADDED:
        connect_pad(event->gdevice.which);
        break;
    case SDL_EVENT_GAMEPAD_REMOVED:
        if (event->gdevice.which == device) {
            disconnect();
            discover();
        }
        break;
    case SDL_EVENT_GAMEPAD_BUTTON_DOWN:
    case SDL_EVENT_GAMEPAD_BUTTON_UP:
        if (pad && event->gbutton.which == device && event->gbutton.button < SDL_GAMEPAD_BUTTON_COUNT)
            button(event->gbutton.button, event->gbutton.down);
        break;
    case SDL_EVENT_GAMEPAD_SENSOR_UPDATE:
        if (pad && event->gsensor.which == device) GyroSample(&event->gsensor);
        break;
    case SDL_EVENT_GAMEPAD_AXIS_MOTION:
        if (!pad || event->gaxis.which != device) break;
        if (event->gaxis.axis == SDL_GAMEPAD_AXIS_LEFT_TRIGGER ||
            event->gaxis.axis == SDL_GAMEPAD_AXIS_RIGHT_TRIGGER) {
            int trigger = event->gaxis.axis == SDL_GAMEPAD_AXIS_LEFT_TRIGGER ? PAD_LT : PAD_RT;
            button(trigger, event->gaxis.value > (held[trigger] ? 4096 : 8192));
        }
        break;
    case SDL_EVENT_MOUSE_MOTION:
        if (!event->motion.xrel && !event->motion.yrel) break;
        navigating = last_pad = false;
        break;
    case SDL_EVENT_KEY_DOWN:
    case SDL_EVENT_MOUSE_BUTTON_DOWN:
    case SDL_EVENT_MOUSE_WHEEL:
        last_pad = false;
        break;
    case SDL_EVENT_WINDOW_FOCUS_LOST:
        focused = false;
        GyroFrame(false, false, 0);
        if (pad) reset();
        break;
    }
}

// Keep the dead zone and amount of travel radial. PM_CmdScale takes the
// largest command component as speed and normalizes direction separately.
// Give that component the full travel, even at 45 degrees. Camera and menu
// motion instead use the Euclidean length of the two components directly.
static void stick(SDL_GamepadAxis first, bool movement, float *x, float *y) {
    float dx = SDL_GetGamepadAxis(pad, first) / 32767.0f;
    float dy = SDL_GetGamepadAxis(pad, first + 1) / 32767.0f;
    float length = hypotf(dx, dy);
    float dz = SDL_clamp(deadzone->value, 0.0f, 0.95f);
    float divisor = movement ? fmaxf(fabsf(dx), fabsf(dy)) : length;
    float scale = length > dz ? (SDL_min(length, 1.0f) - dz) / ((1.0f - dz) * divisor) : 0;
    *x = dx * scale;
    *y = dy * scale;
}

void PadFrame(bool focus) {
    if (!initialized) return;
    if (enabled->modified) {
        enabled->modified = qfalse;
        if (!enabled->integer) disconnect();
        else if (!pad) discover();
    }
    focused = focus;
    if (!pad) {
        GyroFrame(focus, false, 0);
        return;
    }
    bool ui = in_guimouse || UI_MenuUp();
    if (ui != menu || !focused) {
        reset();
        // Pause remembers the selected button. Confirm it immediately when
        // opening with the pad, until the player moves a pointer.
        navigating = focused && ui && last_pad;
    }
    menu = ui;
    if (!focused) {
        GyroFrame(false, false, 0);
        return;
    }
    SDL_UpdateGamepads();
    int now = Sys_Milliseconds();
    float dt = last_time ? SDL_clamp(now - last_time, 0, 100) * 0.001f : 0;
    last_time = now;
    GyroFrame(true, !menu && cls.state == CA_ACTIVE, dt);
    float x, y, rx, ry;
    stick(SDL_GAMEPAD_AXIS_LEFTX, !menu, &x, &y);
    stick(SDL_GAMEPAD_AXIS_RIGHTX, false, &rx, &ry);
    if (x || y || (!menu && (rx || ry))) last_pad = true;
    if (menu) {
        if (in_guimouse && (x || y)) {
            navigating = false;
            float travel = dt * cls.glconfig.vidHeight * 1.25f;
            cursor_x += x * travel;
            cursor_y += y * travel;
            int dx = (int)cursor_x, dy = (int)cursor_y;
            CL_MouseEvent(dx, dy, now);
            cursor_x -= dx;
            cursor_y -= dy;
        }
        return;
    }
    // CL_JoystickMove multiplies movement by 256/32768 and look by 1/32768.
    CL_JoystickEvent(AXIS_SIDE, lroundf(x * 16256), now);
    CL_JoystickEvent(AXIS_FORWARD, lroundf(y * 16256), now);
    float speed = SDL_clamp(look->value, 0.0f, 4.0f) * 32767;
    CL_JoystickEvent(AXIS_UP, lroundf(rx * speed), now);
    CL_JoystickEvent(AXIS_ROLL, lroundf(ry * speed), now);
}

// Called after the retail UI has drawn its views. Keep movies and save
// thumbnails free of prompts. Normal gameplay has no permanent strip.
static void hints(pad_hints_t mode) {
    DrawPadHints(pad, mode, layout(SDL_GAMEPAD_BUTTON_SOUTH), labels->integer);
}

bool PadNavigatingMenu(void) {
    return pad && last_pad && navigating;
}

void PadDrawHints(void) {
    if (!focused || cls.takingScreenshot || cls.state == CA_CINEMATIC) return;
    if (GyroStatus() != GYRO_IDLE) {
        DrawGyroStatus(GyroStatus());
        return;
    }
    if (!pad || !last_pad || !prompts->integer) return;
    if (menu && UI_MenuUp()) {
        if (UI_BindActive()) hints(PAD_WAIT);
        else if (navigating && UI_BindListActive()) hints(PAD_BIND);
        else if (navigating && UI_SaveGridActive()) hints(can_save() ? PAD_GRID : PAD_BROWSE);
        else hints(PAD_MENU);
    } else if (!menu && cls.state == CA_ACTIVE && cl.snap.valid &&
               !(cl.snap.ps.stats[STAT_CINEMATIC] & 1)) {
        if (held[SDL_GAMEPAD_BUTTON_RIGHT_STICK]) hints(PAD_SAVE);
        else if (held[SDL_GAMEPAD_BUTTON_LEFT_STICK]) hints(PAD_ASSIGN);
    }
}
