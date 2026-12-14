// Forward browser events through the same SDL queue as the native host.
#include "q_shared.h"
#include "client.h"
#include "host.h"
#include "gamepad.h"
#include "aspect.h"
#include <emscripten.h>

EM_JS(int, WebStorageKB, (void), {
    return Module['freeKB'];
});

EM_JS(void, WebAudio, (const int16_t *pcm, int frames), {
    const samples = HEAP16.slice(pcm >> 1, (pcm >> 1) + frames * 2);
    postMessage({type:'audio', samples}, [samples.buffer]);
});

static void push(SDL_Event *event) {
    if (!SDL_PushEvent(event)) Sys_Error("SDL input queue: %s", SDL_GetError());
}

EMSCRIPTEN_KEEPALIVE void AliceKey(const char *name, int down, int repeat, int text) {
    SDL_Event event = {0};
    event.key.key = SDL_GetKeyFromName(name);
    if (event.key.key) {
        event.type = down ? SDL_EVENT_KEY_DOWN : SDL_EVENT_KEY_UP;
        event.key.scancode = SDL_GetScancodeFromKey(event.key.key, NULL);
        event.key.down = down;
        event.key.repeat = repeat;
        push(&event);
    }
    if (down && text >= 32 && text < 127) {
        static char ascii[128][2];
        ascii[text][0] = text;
        SDL_Event character = {0};
        character.type = SDL_EVENT_TEXT_INPUT;
        character.text.text = ascii[text];
        push(&character);
    }
}

EMSCRIPTEN_KEEPALIVE void AliceMotion(double x, double y, int relative) {
    if (relative) {
        SDL_Event event = {0};
        event.type = SDL_EVENT_MOUSE_MOTION;
        event.motion.xrel = x;
        event.motion.yrel = y;
        push(&event);
    } else if (in_guimouse) {
        int w = cls.glconfig.vidWidth, h = cls.glconfig.vidHeight;
        int cursor = (int)(x * w) - AliceUILeft(w, h);
        CL_SetMousePos(SDL_clamp(cursor, 0, AliceUIWidth(w, h)), SDL_clamp((int)(y * h), 0, h));
    }
}

EMSCRIPTEN_KEEPALIVE void AliceButton(int button, int down) {
    SDL_Event event = {0};
    event.type = down ? SDL_EVENT_MOUSE_BUTTON_DOWN : SDL_EVENT_MOUSE_BUTTON_UP;
    event.button.down = down;
    event.button.button = button;
    push(&event);
}

EMSCRIPTEN_KEEPALIVE void AliceWheel(double y) {
    SDL_Event event = {0};
    event.type = SDL_EVENT_MOUSE_WHEEL;
    event.wheel.y = y;
    push(&event);
}

EMSCRIPTEN_KEEPALIVE void AliceFocus(int focus) {
    SDL_Event event = {0};
    event.type = focus ? SDL_EVENT_WINDOW_FOCUS_GAINED : SDL_EVENT_WINDOW_FOCUS_LOST;
    push(&event);
}

EMSCRIPTEN_KEEPALIVE void AliceQuit(void) { Cbuf_AddText("quit\n"); }

// The browser exposes the W3C standard layout on the page, not in the worker.
// SDL virtual triggers use the full signed range, as do the four sticks.
EMSCRIPTEN_KEEPALIVE int AlicePad(int buttons, int lx, int ly, int rx, int ry, int lt, int rt) {
    static SDL_Joystick *pad;
    if (buttons < 0) {
        VirtualPadShutdown();
        pad = NULL;
        return 1;
    }
    if (!pad) pad = VirtualPadAttach("Browser gamepad", false);
    if (!pad) return 0;
    static const SDL_GamepadButton layout[] = {
        SDL_GAMEPAD_BUTTON_SOUTH, SDL_GAMEPAD_BUTTON_EAST, SDL_GAMEPAD_BUTTON_WEST,
        SDL_GAMEPAD_BUTTON_NORTH, SDL_GAMEPAD_BUTTON_LEFT_SHOULDER, SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER,
        SDL_GAMEPAD_BUTTON_INVALID, SDL_GAMEPAD_BUTTON_INVALID, // Analog triggers below.
        SDL_GAMEPAD_BUTTON_BACK, SDL_GAMEPAD_BUTTON_START,
        SDL_GAMEPAD_BUTTON_LEFT_STICK, SDL_GAMEPAD_BUTTON_RIGHT_STICK,
        SDL_GAMEPAD_BUTTON_DPAD_UP, SDL_GAMEPAD_BUTTON_DPAD_DOWN,
        SDL_GAMEPAD_BUTTON_DPAD_LEFT, SDL_GAMEPAD_BUTTON_DPAD_RIGHT, SDL_GAMEPAD_BUTTON_GUIDE,
    };
    for (int i = 0; i < SDL_arraysize(layout); ++i)
        if (layout[i] != SDL_GAMEPAD_BUTTON_INVALID)
            SDL_SetJoystickVirtualButton(pad, layout[i], (buttons & (1 << i)) != 0);
    const int axes[] = {lx, ly, rx, ry, lt, rt};
    for (int i = 0; i < SDL_arraysize(axes); ++i) SDL_SetJoystickVirtualAxis(pad, i, axes[i]);
    return 1;
}
