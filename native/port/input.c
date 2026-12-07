#include "q_shared.h"
#include "client.h"
#include "keycodes.h"
#include "host.h"
#include "gamepad.h"

static int wheel_up;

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

void InputFrame(void) {
    bool focus = window && (SDL_GetWindowFlags(window) & SDL_WINDOW_INPUT_FOCUS);
    PadFrame(focus || hidden);
    if (hidden || !window) return;
    if (focus != SDL_GetWindowRelativeMouseMode(window))
        SDL_SetWindowRelativeMouseMode(window, focus);
}

static sysEvent_t Event(sysEventType_t kind, int a, int b) {
    return (sysEvent_t){Sys_Milliseconds(), kind, a, b, 0, NULL};
}

sysEvent_t Sys_GetEvent(void) {
    SDL_Event e;
    if (wheel_up) {
        int key = wheel_up;
        wheel_up = 0;
        return Event(SE_KEY, key, 0);
    }
    while (SDL_PollEvent(&e)) {
        PadEvent(&e);
        int code;
        switch (e.type) {
        case SDL_EVENT_QUIT:
        case SDL_EVENT_WINDOW_CLOSE_REQUESTED:
            Cbuf_AddText("quit\n");
            break;
        case SDL_EVENT_WINDOW_FOCUS_LOST:
            Key_ClearStates();
            break;
        case SDL_EVENT_KEY_DOWN: case SDL_EVENT_KEY_UP:
            code = Key(&e.key);
            if (code) return Event(SE_KEY, code, e.key.down);
            break;
        case SDL_EVENT_TEXT_INPUT:
            if (e.text.text[0] && !e.text.text[1]) return Event(SE_CHAR, e.text.text[0], 0);
            break;
        case SDL_EVENT_MOUSE_MOTION:
            return Event(SE_MOUSE, (int)e.motion.xrel, (int)e.motion.yrel);
        case SDL_EVENT_MOUSE_BUTTON_DOWN: case SDL_EVENT_MOUSE_BUTTON_UP:
            code = Mouse(e.button.button);
            if (code) return Event(SE_KEY, code, e.button.down);
            break;
        case SDL_EVENT_MOUSE_WHEEL:
            if (e.wheel.y) {
                wheel_up = e.wheel.y > 0 ? K_MWHEELUP : K_MWHEELDOWN;
                return Event(SE_KEY, wheel_up, 1);
            }
            break;
        }
    }
    return Event(SE_NONE, 0, 0);
}
